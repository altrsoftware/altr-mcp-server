import urllib.parse

from altr_mcp.utils import api
from altr_mcp.utils import database
from altr_mcp.settings import get_settings

# database_type_enum values on a connected tag.
SNOWFLAKE = 9
DATABRICKS = 24

_PAGE = 50
_VALUES_PAGE = 100


def _seg(value) -> str:
    return urllib.parse.quote(str(value), safe='')


def _base() -> str:
    return f"{get_settings().altr_api_base_url}/v1/tag/masking"


async def list_tags(params: dict, auth) -> dict:
    """Every connected tag matching params, paged by contiguous_id.

    Returns the first failed response as it came back.
    """
    params = {"limit": _PAGE, **params}
    items: list = []
    while True:
        page = await api.request("GET", _base() + "/", auth, params)
        if page.get("success") is False:
            return page
        items += page.get("items") or []
        cursor = page.get("contiguous_id")
        if not cursor:
            return {"items": items}
        if cursor == params.get("contiguous_id"):
            return {"success": False,
                    "message": "The tag list returned the cursor it was just sent."}
        params["contiguous_id"] = cursor


async def connect_tag(data: dict, auth) -> dict:
    return await api.request("PUT", _base() + "/", auth, {}, data)


async def find_database(name: str, database_type: str, auth) -> dict | None:
    """The ALTR data source with this friendly name and type, or None.

    The name filter is a contains match, so every page is read for the exact
    one. Raises ValueError when the lookup fails.
    """
    seen = 0
    while True:
        params = {"friendlyDatabaseName": name, "databaseType": database_type,
                  "offset": seen}
        response = await database._get_databases(params, auth)
        if response.get("success") is False:
            raise ValueError(
                f"Could not look up data source {name!r}: "
                f"{response.get('message') or response.get('status_code')}")
        data = response.get("data") or {}
        records = data.get("databases") or []
        for record in records:
            if (record.get("friendlyDatabaseName") == name
                    and record.get("databaseType") == database_type):
                return record
        seen += len(records)
        if not records or seen >= (data.get("count") or 0):
            return None


async def delete_altr_tag(tag_group_id: str, auth, ignore_errors: bool = False):
    return await api.request(
        "DELETE", f"{_base()}/tag/{_seg(tag_group_id)}", auth,
        {"ignore_errors": str(ignore_errors).lower()})


async def make_altr_tag_values_request(tag_name: str, auth) -> dict:
    """Every Snowflake tag value whose tag matches tag_name, paged by offset."""
    url = f"{get_settings().altr_api_base_url}/v1/dis/tags/v2/tags/list"
    tags: list = []
    while True:
        params = {"filter": tag_name, "limit": _VALUES_PAGE, "offset": len(tags)}
        page = await api.request("GET", url, auth, params)
        if page.get("success") is False:
            return page
        batch = page.get("tags") or []
        tags += batch
        total = (page.get("totals") or {}).get("tagCount", 0)
        if not batch or len(tags) >= total:
            return {"tags": tags}


async def get_tag_by_group_id(tag_group_id: str, auth) -> dict:
    return await api.request("GET", f"{_base()}/tag/{_seg(tag_group_id)}", auth, {})


async def get_tag_by_details(
        db_id: int, database_name: str,
        tag_name: str, schema_name: str, auth,
        protection_type: str = None) -> dict:
    url = (
        f"{_base()}"
        f"/database/{_seg(db_id)}"
        f"/database-name/{_seg(database_name)}"
        f"/tag-name/{_seg(tag_name)}"
        f"/schema-name/{_seg(schema_name)}"
    )
    params = {}
    if protection_type is not None:
        params["protection-type"] = protection_type
    return await api.request("GET", url, auth, params)


async def create_tag_by_group_id(
        tag_group_id: str, auth, data: dict) -> dict:
    return await api.request(
        "PUT", f"{_base()}/tag/{_seg(tag_group_id)}", auth, {}, data)


async def delete_tag_by_details(auth, data: dict,
                                ignore_errors: bool = False) -> dict:
    params = {"ignore_errors": str(ignore_errors).lower()}
    return await api.request("DELETE", _base() + "/", auth, params, data)
