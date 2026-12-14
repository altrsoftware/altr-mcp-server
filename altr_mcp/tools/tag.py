from fastmcp import FastMCP
from mcp.types import ToolAnnotations

from altr_mcp.settings import get_settings
from altr_mcp.utils import tag
from altr_mcp.utils.logging import log_tool

PROTECTION_TYPES = (
    "governed", "governed-pushdown", "tokenized-vault",
    "encryption-fpe", "encryption-fpe-pushdown")
FPE_TYPES = ("encryption-fpe", "encryption-fpe-pushdown")
FPE_ALPHABETS = ("numeric", "alphabetic", "alphanumeric")
FPE_RUNTIMES = ("udf", "container")
PLATFORMS = {"snowflake": tag.SNOWFLAKE, "databricks": tag.DATABRICKS}
DATA_SOURCE_TYPES = {
    "snowflake_external_functions": "snowflake", "databricks": "databricks"}


def _failure(response: dict) -> str:
    if "body" in response:
        body = (response.get("body") or "").strip()[:200]
        return f"HTTP {response.get('status_code')}" + (f": {body}" if body else "")
    return str(response.get("message"))


def _check_fpe(options, protection_type: str) -> dict:
    """FPE options as the console sends them, with fpe_runtime set.

    encryption-fpe runs on the ALTR UDF unless "container" is chosen; the
    pushdown type always runs in the encryption container.
    """
    if not isinstance(options, dict):
        raise ValueError(
            "encryption_fpe_options is required for an FPE protection type: "
            "a dict with key_name, tweak_name and alphabet.")
    missing = [k for k in ("key_name", "tweak_name", "alphabet") if not options.get(k)]
    if missing:
        raise ValueError(f"encryption_fpe_options needs {', '.join(missing)}.")
    if options["alphabet"] not in FPE_ALPHABETS:
        raise ValueError(f"alphabet must be one of {', '.join(FPE_ALPHABETS)}.")
    unknown = set(options) - {
        "key_name", "tweak_name", "alphabet", "is_padded", "fpe_runtime"}
    if unknown:
        raise ValueError(
            f"encryption_fpe_options does not take {', '.join(sorted(unknown))}.")
    options = dict(options)
    runtime = options.get("fpe_runtime")
    if protection_type == "encryption-fpe-pushdown":
        if runtime not in (None, "container"):
            raise ValueError(
                'encryption-fpe-pushdown runs only in the encryption container: '
                'fpe_runtime must be "container".')
        options["fpe_runtime"] = "container"
    else:
        if runtime not in (None, *FPE_RUNTIMES):
            raise ValueError('fpe_runtime must be "udf" or "container".')
        options["fpe_runtime"] = runtime or "udf"
    return options


async def _data_source(name: str) -> tuple[dict, str]:
    """The Snowflake or Databricks data source with this friendly name."""
    auth = get_settings().auth
    found = []
    for data_source_type, platform in DATA_SOURCE_TYPES.items():
        record = await tag.find_database(name, data_source_type, auth)
        if record is not None:
            found.append((record, platform))
    if not found:
        raise ValueError(
            f"No Snowflake or Databricks data source is named {name!r}. "
            "Use the friendlyDatabaseName from get_databases.")
    if len(found) > 1:
        raise ValueError(
            f"Both a Snowflake and a Databricks data source are named {name!r}.")
    return found[0]


def register(mcp: FastMCP) -> None:

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_tags(
            platform: str | None = None,
            tag_name: str | None = None) -> dict:
        """List the tags connected to ALTR, which masking policies can use.

        Snowflake tags and Databricks governed tags are both listed. Each
        item has `tag_group_id`, `tag_name`, `database_id` (the ALTR data
        source), `database_type_enum` (9 Snowflake, 24 Databricks) and its
        status: `masking_pending` while ALTR applies it, then
        `masking_applied` or `masking_failed` (with `error` and, on
        Databricks, `conflicts`). The status object's `protection_type`
        tells a tag policy from a pushdown one. On a Databricks tag,
        `database_name` is the metastore ID and `schema_name` the data
        source ID; pass them as they are to `disconnect_tag_by_details`.

        Args:
            platform: Optional "snowflake" or "databricks".
            tag_name: Optional exact tag name, to list every place it is
                connected.
        """
        params: dict = {}
        if platform is not None:
            if platform not in PLATFORMS:
                raise ValueError('platform must be "snowflake" or "databricks".')
            params["database_type_enum"] = PLATFORMS[platform]
        if tag_name is not None:
            params["tag_name"] = tag_name
        else:
            params["sort_by"] = "friendly_name"
        response = await tag.list_tags(params, get_settings().auth)
        if response.get("success") is False:
            raise ValueError(f"Could not list tags: {_failure(response)}")
        return {"success": True, "data": response, "error": None}

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=True))
    @log_tool
    async def disconnect_tag(tag_group_id: str, ignore_errors: bool = False) -> dict:
        """Disconnect a tag from ALTR, removing its masking.

        Works for Snowflake and Databricks tags. ALTR disconnects it in the
        background; `get_tags` shows it pending until it is gone.

        Args:
            tag_group_id: Tag group identifier from `get_tags`.
            ignore_errors: Force the disconnect even if ALTR cannot clean
                up the database. As in the console, try without it first;
                it can leave masking objects behind in the database.
        """
        response = await tag.delete_altr_tag(
            tag_group_id, get_settings().auth, ignore_errors)
        if response.get("success") is False:
            raise ValueError(f"Could not disconnect the tag: {_failure(response)}")
        return {"success": True, "data": response, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_tag_values(tag_name: str) -> dict:
        """List the values of a Snowflake tag, for `tag_value` in rules.

        SNOWFLAKE ONLY. The match is a contains match on the tag name, so
        check each item's tag name. A Databricks governed tag's allowed
        values are not available through this server: use the values
        defined on the tag in Databricks, or `all_values` in a rule.

        Args:
            tag_name: Tag name (from `get_tags`).
        """
        settings = get_settings()
        response = await tag.make_altr_tag_values_request(tag_name, settings.auth)
        if response.get("success") is False:
            raise ValueError(f"Could not list tag values: {_failure(response)}")
        return {"success": True, "data": response, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_tag_details_by_group_id(tag_group_id: str) -> dict:
        """Get a connected tag by its group ID, with its masking status.

        Works for Snowflake and Databricks tags. Use `get_tags` to find the
        tag_group_id.

        Args:
            tag_group_id: Tag group identifier from `get_tags`.
        """
        settings = get_settings()
        response = await tag.get_tag_by_group_id(tag_group_id, settings.auth)
        if response.get("success") is False:
            raise ValueError(f"Could not read the tag: {_failure(response)}")
        return {"success": True, "data": response, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_tag_details(
            database_id: int,
            database_name: str,
            tag_name: str,
            schema_name: str,
            protection_type: str | None = None
            ) -> dict:
        """Get a connected tag by its database, schema and name.

        Use the values from `get_tags`. For a Databricks tag,
        database_name is the metastore ID and schema_name the data source
        ID, as `get_tags` lists them.

        Args:
            database_id: Numeric ALTR data source ID.
            database_name: Database name as `get_tags` lists it.
            tag_name: Tag name.
            schema_name: Schema name as `get_tags` lists it.
            protection_type: Optional filter — "governed",
                "governed-pushdown", "tokenized-vault", "encryption-fpe"
                or "encryption-fpe-pushdown".
        """
        settings = get_settings()
        response = await tag.get_tag_by_details(
            database_id, database_name, tag_name, schema_name, settings.auth,
            protection_type)
        if response.get("success") is False:
            raise ValueError(f"Could not read the tag: {_failure(response)}")
        return {"success": True, "data": response, "error": None}

    @mcp.tool()
    @log_tool
    async def update_tag(
            tag_group_id: str,
            database_id: int,
            friendly_name: str,
            protection_type: str,
            custom_role_provider_enabled: bool = False,
            mask_data_type_list: str | list[str] | None = None,
            encryption_fpe_options: dict | None = None
            ) -> dict:
        """Replace a connected Snowflake tag's masking configuration.

        SNOWFLAKE ONLY: the API refuses this for a Databricks tag. The
        console has no edit; it disconnects and connects the tag again.
        Every setting is replaced: read the tag with
        `get_tag_details_by_group_id` and pass its current values for
        anything that should not change.

        Args:
            tag_group_id: Tag group identifier from `get_tags`.
            database_id: Numeric ALTR data source ID.
            friendly_name: Display name for the tag in ALTR.
            protection_type: Required: "governed", "governed-pushdown",
                "tokenized-vault", "encryption-fpe" or
                "encryption-fpe-pushdown".
            custom_role_provider_enabled: Enable custom role provider UDF.
            mask_data_type_list: Optional list of data types to mask.
            encryption_fpe_options: Required for an FPE type: 'alphabet'
                ("numeric"|"alphabetic"|"alphanumeric"), 'key_name',
                'tweak_name', optional 'is_padded' (bool) and 'fpe_runtime'
                ("udf", the default, or "container"; the pushdown type
                always runs in the container).
        """
        if protection_type not in PROTECTION_TYPES:
            raise ValueError(
                f"protection_type must be one of {', '.join(PROTECTION_TYPES)}.")
        data = {
            "database_id": database_id,
            "friendly_name": friendly_name,
            "masking": {
                "protection_type": protection_type,
                "custom_role_provider": {
                    "enabled": custom_role_provider_enabled
                },
            },
        }
        if mask_data_type_list is not None:
            if isinstance(mask_data_type_list, str):
                mask_data_type_list = [mask_data_type_list]
            data["masking"]["mask_data_type_list"] = mask_data_type_list
        if protection_type in FPE_TYPES:
            data["masking"]["encryption_fpe_options"] = _check_fpe(
                encryption_fpe_options, protection_type)
        elif encryption_fpe_options is not None:
            raise ValueError(
                "encryption_fpe_options applies only to an FPE protection type.")

        response = await tag.create_tag_by_group_id(
            tag_group_id, get_settings().auth, data)
        if response.get("success") is False:
            raise ValueError(f"Could not update the tag: {_failure(response)}")
        return {"success": True, "data": response, "error": None}

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=True))
    @log_tool
    async def disconnect_tag_by_details(
            database_id: int,
            database_name: str,
            schema_name: str,
            tag_name: str,
            ignore_errors: bool = False
            ) -> dict:
        """Disconnect a tag by its database, schema and name, as the console does.

        Use the values from `get_tags`. For a Databricks tag, database_name
        is the metastore ID and schema_name the data source ID, as
        `get_tags` lists them. ALTR disconnects it in the background.

        Args:
            database_id: Numeric ALTR data source ID.
            database_name: Database name as `get_tags` lists it.
            schema_name: Schema name as `get_tags` lists it.
            tag_name: Tag name to disconnect.
            ignore_errors: Force the disconnect even if ALTR cannot clean
                up the database. As in the console, try without it first.
        """
        data = {
            "database_id": database_id,
            "database_name": database_name,
            "schema_name": schema_name,
            "tag_name": tag_name,
        }
        response = await tag.delete_tag_by_details(
            get_settings().auth, data, ignore_errors)
        if response.get("success") is False:
            raise ValueError(f"Could not disconnect the tag: {_failure(response)}")
        return {"success": True, "data": response, "error": None}

    @mcp.tool()
    @log_tool
    async def connect_tag(
            data_source: str,
            tag_name: str,
            schema_name: str | None = None,
            tag_database: str | None = None,
            protection_type: str | None = None,
            custom_role_provider_enabled: bool = False,
            encryption_fpe_options: dict | None = None
            ) -> dict:
        """Connect a Snowflake tag or a Databricks governed tag to ALTR,
        so masking policies can use it.

        ALTR applies it in the background: `get_tags` shows it pending,
        then applied or failed. A masking policy names a tag connected
        here.

        **Snowflake:** pass the tag's schema_name, and tag_database when
        the tag lives in another database than the data source's. The
        default protection type is "governed" (ALTR masking);
        "governed-pushdown" is Snowflake native masking, and the
        tokenization and FPE types need those features. A tag policy is
        created on a "governed" tag, a pushdown policy on a pushdown one.

        **Databricks:** pass the data source and the governed tag's key as
        tag_name, nothing else. The tag must already exist in Databricks;
        ALTR does not check, and the connection fails if it doesn't.
        Masking is always Databricks native masking ("governed-pushdown").

        Args:
            data_source: Friendly name of the Snowflake or Databricks data
                source (`friendlyDatabaseName` from `get_databases`).
            tag_name: Snowflake tag name, or Databricks governed tag key.
            schema_name: Snowflake only, required: the tag's schema.
            tag_database: Snowflake only: the database holding the tag, if
                not the data source's own database.
            protection_type: Snowflake only: "governed" (default),
                "governed-pushdown", "tokenized-vault", "encryption-fpe" or
                "encryption-fpe-pushdown".
            custom_role_provider_enabled: Snowflake only: use the custom
                role provider UDF.
            encryption_fpe_options: Snowflake FPE types only, required:
                'key_name', 'tweak_name', 'alphabet' ("numeric",
                "alphabetic" or "alphanumeric"), optional 'is_padded' and
                'fpe_runtime' ("udf", the default, or "container"; the
                pushdown type always runs in the container).
        """
        record, platform = await _data_source(data_source)
        data: dict = {
            "database_id": record.get("id"),
            "tag_name": tag_name,
            "friendly_name": tag_name,
        }
        if platform == "databricks":
            given = [name for name, value in (
                ("schema_name", schema_name), ("tag_database", tag_database),
                ("encryption_fpe_options", encryption_fpe_options)) if value is not None]
            if custom_role_provider_enabled:
                given.append("custom_role_provider_enabled")
            if protection_type not in (None, "governed-pushdown"):
                given.append("protection_type")
            if given:
                raise ValueError(
                    f"A Databricks governed tag takes only data_source and "
                    f"tag_name, not {', '.join(given)}.")
            data["masking"] = {"protection_type": "governed-pushdown"}
        else:
            if not schema_name:
                raise ValueError("schema_name is required for a Snowflake tag.")
            protection_type = protection_type or "governed"
            if protection_type not in PROTECTION_TYPES:
                raise ValueError(
                    f"protection_type must be one of {', '.join(PROTECTION_TYPES)}.")
            masking: dict = {
                "custom_role_provider": {"enabled": custom_role_provider_enabled},
                "protection_type": protection_type,
            }
            if protection_type in FPE_TYPES:
                masking["encryption_fpe_options"] = _check_fpe(
                    encryption_fpe_options, protection_type)
            elif encryption_fpe_options is not None:
                raise ValueError(
                    "encryption_fpe_options applies only to an FPE protection type.")
            data["database_name"] = tag_database or record.get("databaseName")
            data["schema_name"] = schema_name
            data["masking"] = masking

        response = await tag.connect_tag(data, get_settings().auth)
        if response.get("success") is False:
            raise ValueError(f"Could not connect the tag: {_failure(response)}")
        return {
            "success": True,
            "data": {
                "platform": platform,
                "message": (
                    "ALTR is connecting the tag. It can take a few minutes; "
                    "get_tags shows it pending, then applied or failed."),
                "response": response,
            },
            "error": None,
        }
