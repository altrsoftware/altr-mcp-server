from altr_mcp.utils import api
from altr_mcp.settings import get_settings


async def _get_databases(params: dict, auth):
    method = "GET"
    url = f"{get_settings().altr_altrnet_base_url}/api/databases"
    return await api.request(method, url, auth, params)


async def list_databases(auth, params: dict | None = None) -> dict:
    """Every data source matching params; the API returns at most 50 a page.

    Returns the first failed response, or {"data": {"databases", "count"}}.
    """
    rows: list = []
    while True:
        # Sorted by id so a data source added while paging can't shift a page.
        page = await _get_databases(
            {**(params or {}), "limit": 50, "offset": len(rows),
             "sortBy": "id", "orderBy": "asc"}, auth)
        if page.get("success") is False:
            return page
        data = page.get("data")
        if not isinstance(data, dict) or "databases" not in data:
            # Such as a gateway's HTML page with a 200.
            return {"success": False, "message": "The API didn't return a data source list."}
        batch = data["databases"] or []
        rows.extend(batch)
        try:
            total = int(data.get("count"))
        except (TypeError, ValueError):
            return {"success": False,
                    "message": "The API didn't return a data source count."}
        if not batch or len(rows) >= total:
            return {"data": {"databases": rows, "count": len(rows)}}


async def list_service_users(auth) -> dict:
    """Every Snowflake service user, following contiguous_id across pages.

    Returns the first failed response, or {"users": [...]}.
    """
    url = f"{get_settings().service_user_base_url}/v1/services/snowflake/users"
    users: list = []
    params: dict = {}
    seen: set = set()
    while True:
        page = await api.request("GET", url, auth, params)
        if page.get("success") is False:
            return page
        if "users" not in page:
            return {"success": False, "message": "The API didn't return a service user list."}
        users.extend(page["users"] or [])
        # A page can be empty while a cursor is still returned.
        cursor = page.get("contiguous_id")
        if not cursor:
            return {"users": users}
        if cursor in seen:
            return {"success": False,
                    "message": "The API returned a paging cursor it had already sent."}
        seen.add(cursor)
        params["contiguous_id"] = cursor


async def _get_database(database_id: int, auth):
    url = f"{get_settings().altr_altrnet_base_url}/api/databases/{database_id}"
    return await api.request("GET", url, auth, {})


async def _get_database_status(database_id: int, auth):
    url = (
        f"{get_settings().altr_altrnet_base_url}"
        f"/api/databases/{database_id}/status"
    )
    return await api.request("GET", url, auth, {})


async def _create_database(data: dict, auth):
    url = f"{get_settings().altr_altrnet_base_url}/api/databases"
    return await api.request("POST", url, auth, {}, data=data)


async def _update_database(database_id: int, data: dict, auth):
    url = f"{get_settings().altr_altrnet_base_url}/api/databases/{database_id}"
    return await api.request("PATCH", url, auth, {}, data=data)


async def _trigger_database_status_sync(database_id: int, auth):
    url = (
        f"{get_settings().altr_altrnet_base_url}"
        f"/api/databases/{database_id}/status"
    )
    return await api.request("PATCH", url, auth, {})


async def _delete_database(
        database_id: int, auth, ignore_errors: bool = False):
    url = f"{get_settings().altr_altrnet_base_url}/api/databases/{database_id}"
    params = {}
    if ignore_errors:
        params["ignoreErrors"] = True
    return await api.request("DELETE", url, auth, params)
