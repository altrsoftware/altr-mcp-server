from fastmcp import FastMCP
from mcp.types import ToolAnnotations

from altr_mcp.settings import get_settings
from altr_mcp.utils import database
from altr_mcp.utils.logging import log_tool
from altr_mcp.utils.results import failure

SNOWFLAKE = "snowflake_external_functions"
DATABRICKS = "databricks"
_SNOWFLAKE_ONLY = ("maxNumberOfConnections", "serviceUserID", "warehouseName",
                   "snowflakeRole", "fpeRuntimeDatabase", "fpeRuntimeSchema")
_DATABRICKS_ONLY = ("databricksServicePrincipalId", "databasePassword",
                    "databricksClusterId")
_ARG_NAMES = {
    "maxNumberOfConnections": "max_number_of_connections",
    "serviceUserID": "service_user_id",
    "warehouseName": "warehouse_name",
    "snowflakeRole": "snowflake_role",
    "fpeRuntimeDatabase": "fpe_runtime_database",
    "fpeRuntimeSchema": "fpe_runtime_schema",
    "databricksServicePrincipalId": "databricks_service_principal_id",
    "databasePassword": "oauth_secret",
    "databricksClusterId": "databricks_cluster_id",
}


def _failed(response) -> bool:
    return isinstance(response, dict) and response.get("success") is False


def _check_positive(name: str, value: int | None) -> None:
    if value is not None and value < 1:
        raise ValueError(f"{name} must be at least 1.")


def _refuse(keys, platform: str) -> None:
    names = ", ".join(_ARG_NAMES[k] for k in keys)
    raise ValueError(f"{names} can't be set on a {platform} data source.")


async def _read_database(database_id: int) -> dict:
    response = await database._get_database(database_id, get_settings().auth)
    if _failed(response):
        raise ValueError(f"Could not read data source {database_id}: {failure(response)}")
    stored = response.get("data", response)
    return stored if isinstance(stored, dict) else {}


def _snowflake_patch(changes: dict, stored: dict) -> dict:
    """The console's Snowflake edit: a credential change resends all three.

    The API refuses a credential change on a service-user data source
    without the service user, and doesn't fall back to the stored warehouse.
    """
    wrong = [k for k in _DATABRICKS_ONLY if k in changes]
    if wrong:
        _refuse(wrong, "Snowflake")
    if ("fpeRuntimeDatabase" in changes) != ("fpeRuntimeSchema" in changes):
        raise ValueError("Pass fpe_runtime_database and fpe_runtime_schema together.")
    data = dict(changes)
    for key in ("fpeRuntimeDatabase", "fpeRuntimeSchema"):
        if data.get(key) == "":
            data[key] = None
    credentials = ("serviceUserID", "warehouseName", "snowflakeRole")
    if any(k in changes for k in credentials):
        for key in credentials:
            if key not in data and stored.get(key):
                data[key] = stored[key]
    return data


def _databricks_patch(changes: dict, stored: dict) -> dict:
    wrong = [k for k in _SNOWFLAKE_ONLY if k in changes]
    if wrong:
        _refuse(wrong, "Databricks")
    if "databricksServicePrincipalId" in changes and "databasePassword" not in changes:
        raise ValueError("A new service principal needs its oauth_secret.")
    data = dict(changes)
    # The API takes a secret only with the service principal, as the console sends it.
    if "databasePassword" in data and "databricksServicePrincipalId" not in data:
        principal = stored.get("databricksServicePrincipalId")
        if not principal:
            raise ValueError(
                "The data source has no stored service principal; pass "
                "databricks_service_principal_id with oauth_secret.")
        data["databricksServicePrincipalId"] = principal
    if "databricksClusterId" in data:
        data["databricksClusterId"] = data["databricksClusterId"].strip() or None
    return data


def register(mcp: FastMCP) -> None:

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_databases() -> dict:
        """List every data source connected to ALTR, across all pages.

        Returns each one's ID (needed for classification jobs), name, type
        and connection metadata.
        """
        response = await database.list_databases(get_settings().auth)
        if _failed(response):
            raise ValueError(f"Could not list data sources: {failure(response)}")
        return {"success": True, "data": response["data"], "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_database_id(database_name: str) -> dict:
        """Get the ALTR database ID for a database name.

        Required before creating classification jobs. The
        database ID is a numeric identifier that ALTR uses
        internally to reference your Snowflake database.

        Typical workflow: After identifying your database with `get_databases`,
        call this to get the ID needed for `create_snowflake_job` or `create_databricks_job`.

        Returns the data sources with exactly this name, or, if none, those
        whose name differs only in case. An empty list means no match.

        Args:
            database_name: Friendly database name as shown
                in the ALTR UI.
        """
        response = await database.list_databases(
            get_settings().auth, {"friendlyDatabaseName": database_name})
        if _failed(response):
            raise ValueError(
                f"Could not look up data source {database_name!r}: {failure(response)}")
        rows = response["data"]["databases"]
        # The API's name filter is a case-insensitive contains match.
        matches = ([r for r in rows if r.get("friendlyDatabaseName") == database_name]
                   or [r for r in rows if str(r.get("friendlyDatabaseName")).casefold()
                       == database_name.casefold()])
        return {"success": True,
                "data": {"databases": matches, "count": len(matches)}, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_service_users() -> dict:
        """List Snowflake service users available for database connections.

        Returns the service user IDs `create_database` needs; Snowflake
        connects only through a service user.
        """
        response = await database.list_service_users(get_settings().auth)
        if _failed(response):
            raise ValueError(f"Could not list service users: {failure(response)}")
        return {"success": True, "data": response, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_database(database_id: int) -> dict:
        """Get one data source's connection settings, as the console's edit
        drawer shows them.

        Returns its name, type, hostname, whether it is connected and
        connecting (isConnected, inProgress), lastConnectedTime, the service
        user, warehouse and role (Snowflake), the service principal and
        compute cluster (Databricks), and the FPE runtime location.
        Passwords and secrets are never returned.

        Args:
            database_id: Numeric ALTR database ID (from `get_databases`).
        """
        settings = get_settings()
        response = await database._get_database(database_id, settings.auth)
        return {"success": True, "data": response, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_database_status(database_id: int) -> dict:
        """Check a data source's connection, as the console's status column
        does.

        Returns isConnected, inProgress (ALTR is still connecting or
        applying a change), lastConnectedTime, missingPermissions (true when
        ALTR lacks a grant) and missingPermissionsDescription, which
        describes each missing grant. Call it after connecting or
        updating a data source, and after `trigger_database_status_sync`.

        Args:
            database_id: Numeric ALTR database ID (from `get_databases`).
        """
        settings = get_settings()
        response = await database._get_database_status(
            database_id, settings.auth)
        return {"success": True, "data": response, "error": None}

    @mcp.tool()
    @log_tool
    async def create_database(
            friendly_database_name: str,
            database_name: str,
            service_user_id: str,
            max_number_of_connections: int | None = None,
            warehouse_name: str | None = None,
            snowflake_role: str | None = None
            ) -> dict:
        """Connect a Snowflake database to ALTR through a service user, as
        the console does.

        The service user (from `get_service_users`) carries the account,
        hostname and key pair. For Databricks, use
        `create_databricks_database`. ALTR connects in the background: check
        with `get_database_status` until inProgress is false.

        Args:
            friendly_database_name: Display name for the data source in ALTR.
            database_name: Snowflake database name (e.g. "MY_DATABASE").
            service_user_id: Service user ID from `get_service_users`.
            max_number_of_connections: Max concurrent connections (default
                5).
            warehouse_name: Snowflake warehouse to use. Defaults to the
                service user's.
            snowflake_role: Snowflake role to use. Defaults to the service
                user's.
        """
        _check_positive("max_number_of_connections", max_number_of_connections)
        data = {
            "friendlyDatabaseName": friendly_database_name,
            "databaseName": database_name,
            "databaseType": SNOWFLAKE,
            "serviceUserID": service_user_id,
        }
        optional = {"maxNumberOfConnections": max_number_of_connections,
                    "warehouseName": warehouse_name,
                    "snowflakeRole": snowflake_role}
        data.update({k: v for k, v in optional.items() if v})
        settings = get_settings()
        response = await database._create_database(data, settings.auth)
        return {"success": True, "data": response, "error": None}

    @mcp.tool()
    @log_tool
    async def create_databricks_database(
            friendly_database_name: str,
            hostname: str,
            databricks_service_principal_id: str,
            oauth_secret: str,
            databricks_cluster_id: str | None = None
            ) -> dict:
        """Connect a Databricks workspace to ALTR through a service principal,
        as the console does.

        ALTR signs in with the service principal's OAuth secret, which is
        stored encrypted and never returned. ALTR connects in the
        background: check with `get_database_status` until inProgress is
        false.

        Args:
            friendly_database_name: Display name for the data source in ALTR.
            hostname: Workspace URL with https
                (e.g. "https://adb-1234567890.azuredatabricks.net").
            databricks_service_principal_id: The service principal's
                application ID (a UUID).
            oauth_secret: An OAuth secret of that service principal.
            databricks_cluster_id: Compute cluster to run on, at most 128
                characters. Omit to run on serverless compute.
        """
        data = {
            "friendlyDatabaseName": friendly_database_name,
            "databaseType": DATABRICKS,
            "hostname": hostname,
            "databricksServicePrincipalId": databricks_service_principal_id,
            "databasePassword": oauth_secret,
        }
        if databricks_cluster_id and databricks_cluster_id.strip():
            data["databricksClusterId"] = databricks_cluster_id.strip()
        settings = get_settings()
        response = await database._create_database(data, settings.auth)
        return {"success": True, "data": response, "error": None}

    @mcp.tool()
    @log_tool
    async def update_database(
            database_id: int,
            friendly_database_name: str | None = None,
            max_number_of_connections: int | None = None,
            service_user_id: str | None = None,
            warehouse_name: str | None = None,
            snowflake_role: str | None = None,
            fpe_runtime_database: str | None = None,
            fpe_runtime_schema: str | None = None,
            databricks_service_principal_id: str | None = None,
            oauth_secret: str | None = None,
            databricks_cluster_id: str | None = None,
            reinvoke: bool = False
            ) -> dict:
        """Change a data source's settings, as the console's edit drawer does.

        Only the settings you pass change. Read the current ones with
        `get_database`.

        Snowflake: friendly_database_name, max_number_of_connections,
        service_user_id, warehouse_name, snowflake_role and the FPE runtime
        location. Changing the service user, warehouse or role makes ALTR
        reconnect; the others are kept from the stored values, and a new
        service user must have the same hostname. The FPE runtime location
        takes fpe_runtime_database and fpe_runtime_schema together; pass ""
        for both to clear it. It can't change while FPE columns or tags use
        it.

        Databricks: friendly_database_name, databricks_service_principal_id,
        oauth_secret and databricks_cluster_id. A new service principal
        needs its oauth_secret; a new secret alone keeps the stored
        service principal. After a new secret or cluster, ALTR checks
        the connection again, as the console does, and returns that
        check as status_sync. The update is saved even if status_sync
        fails; a 400 there means a check was already running, so read
        `get_database_status` later.

        reinvoke=true retries a Snowflake data source whose connection
        failed, as the console's Retry Connection button does; pass nothing
        else with it. Credential and cluster changes are refused while ALTR
        is still connecting (inProgress).

        Args:
            database_id: Numeric ALTR database ID (from `get_databases`).
            friendly_database_name: New display name.
            max_number_of_connections: Max concurrent connections
                (Snowflake).
            service_user_id: Service user ID from `get_service_users`
                (Snowflake).
            warehouse_name: Snowflake warehouse.
            snowflake_role: Snowflake role.
            fpe_runtime_database: Database of the FPE runtime location
                (Snowflake).
            fpe_runtime_schema: Schema of the FPE runtime location
                (Snowflake).
            databricks_service_principal_id: Service principal application
                ID (Databricks).
            oauth_secret: The service principal's OAuth secret (Databricks).
            databricks_cluster_id: Compute cluster ID (Databricks); "" runs
                on serverless compute.
            reinvoke: Retry a failed Snowflake connection.
        """
        _check_positive("max_number_of_connections", max_number_of_connections)
        changes = {
            "friendlyDatabaseName": friendly_database_name,
            "maxNumberOfConnections": max_number_of_connections,
            "serviceUserID": service_user_id,
            "warehouseName": warehouse_name,
            "snowflakeRole": snowflake_role,
            "fpeRuntimeDatabase": fpe_runtime_database,
            "fpeRuntimeSchema": fpe_runtime_schema,
            "databricksServicePrincipalId": databricks_service_principal_id,
            "databasePassword": oauth_secret,
            "databricksClusterId": databricks_cluster_id,
        }
        changes = {k: v for k, v in changes.items() if v is not None}
        if reinvoke and changes:
            raise ValueError(
                "reinvoke retries the connection as it is; pass no other setting with it.")
        if not reinvoke and not changes:
            raise ValueError("Pass at least one setting to change, or reinvoke=true.")

        settings = get_settings()
        stored = await _read_database(database_id)
        db_type = stored.get("databaseType")
        if reinvoke:
            if db_type != SNOWFLAKE:
                raise ValueError("reinvoke retries Snowflake data sources only.")
            data = {"reinvoke": True}
        elif db_type == SNOWFLAKE:
            data = _snowflake_patch(changes, stored)
        elif db_type == DATABRICKS:
            data = _databricks_patch(changes, stored)
        else:
            raise ValueError(
                f"Data source {database_id} is of type {db_type}, which this tool doesn't update.")

        response = await database._update_database(
            database_id, data, settings.auth)
        result = {"success": True, "data": response, "error": None}
        recheck = "databasePassword" in data or "databricksClusterId" in data
        if recheck and not _failed(response):
            result["status_sync"] = await database._trigger_database_status_sync(
                database_id, settings.auth)
        return result

    @mcp.tool()
    @log_tool
    async def trigger_database_status_sync(database_id: int) -> dict:
        """Check a data source's connection again, as the console's Check
        Connection button does.

        Sets inProgress until the check finishes; read the result with
        `get_database_status`. Refused with HTTP 400 while a check or change
        is already in progress.

        Args:
            database_id: Numeric ALTR database ID (from `get_databases`).
        """
        settings = get_settings()
        response = await database._trigger_database_status_sync(
            database_id, settings.auth)
        return {"success": True, "data": response, "error": None}

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=True))
    @log_tool
    async def disconnect_database(
            database_id: int,
            ignore_errors: bool = False
            ) -> dict:
        """Disconnect a data source from ALTR.

        Removes the ALTR connection to the data source; the database itself
        is not affected. Refused while columns are protected, row policies,
        connected Snowflake tags or Databricks pushdown policies still use
        it, and while ALTR is connecting (inProgress). A Snowflake data
        source is removed in the background.

        Args:
            database_id: Numeric ALTR database ID (from `get_databases`).
            ignore_errors: Snowflake only: force removal even if cleanup in
                Snowflake fails, as the console's Force Remove does. ALTR
                objects may then be left in Snowflake to review by hand.
        """
        settings = get_settings()
        response = await database._delete_database(
            database_id, settings.auth, ignore_errors)
        return {"success": True, "data": response, "error": None}
