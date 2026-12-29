"""Integration tests for database tools (altr_mcp/tools/database.py).

Tests the database tools using pytest-httpx to mock HTTP responses.
Verifies the {success, data, error} response shape for happy paths.
"""
import json

import httpx
import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pytest_httpx import HTTPXMock

from altr_mcp.tools.database import register
from tests.integration.conftest import get_tool


BASE = "https://altrnet.live.altr.com"
HOST = "https://adb-1234567890.azuredatabricks.net"
SP = "6f1c2a8e-3b4d-4e5f-9a0b-1c2d3e4f5a6b"


@pytest.fixture
def mcp():
    _mcp = FastMCP("test")
    register(_mcp)
    return _mcp


# ── get_databases ───────────────────────────────────────────────────────

LIST = f"{BASE}/api/databases"
SU = "https://test-org.service-user.live.altr.com/v1/services/snowflake/users"


def _rows(first, n, name="DB"):
    return [{"id": i, "friendlyDatabaseName": f"{name} {i}",
             "databaseType": "snowflake_external_functions"}
            for i in range(first, first + n)]


def _list_page(httpx_mock, rows, count, offset=0, **params):
    query = {"limit": "50", "offset": str(offset), "sortBy": "id",
             "orderBy": "asc", **params}
    httpx_mock.add_response(
        url=httpx.URL(LIST, params=query),
        json={"data": {"databases": rows, "count": count}, "success": True})


async def test_get_databases_reads_every_page(httpx_mock: HTTPXMock, test_env, mcp):
    """The API returns at most 50 a page; the tool reads them all."""
    _list_page(httpx_mock, _rows(1, 50), 120)
    _list_page(httpx_mock, _rows(51, 50), 120, offset=50)
    _list_page(httpx_mock, _rows(101, 20), 120, offset=100)
    fn = await get_tool(mcp, "get_databases")
    result = await fn()
    assert result["error"] is None
    assert [r["id"] for r in result["data"]["databases"]] == list(range(1, 121))
    assert result["data"]["count"] == 120


async def test_get_databases_empty(httpx_mock: HTTPXMock, test_env, mcp):
    _list_page(httpx_mock, [], 0)
    fn = await get_tool(mcp, "get_databases")
    result = await fn()
    assert result["data"] == {"databases": [], "count": 0}


async def test_get_databases_stops_on_a_short_listing(httpx_mock: HTTPXMock, test_env, mcp):
    """A count larger than the rows the API has doesn't loop forever."""
    _list_page(httpx_mock, _rows(1, 3), 10)
    _list_page(httpx_mock, [], 10, offset=3)
    fn = await get_tool(mcp, "get_databases")
    result = await fn()
    assert result["data"]["count"] == 3


@pytest.mark.parametrize("count", ["n/a", None])
async def test_get_databases_refuses_a_listing_without_a_count(
        httpx_mock: HTTPXMock, test_env, mcp, count):
    """Without a count, a partial list would look complete."""
    _list_page(httpx_mock, _rows(1, 50), count)
    fn = await get_tool(mcp, "get_databases")
    with pytest.raises(ToolError, match="didn't return a data source count"):
        await fn()


async def test_get_databases_reads_a_count_sent_as_text(
        httpx_mock: HTTPXMock, test_env, mcp):
    _list_page(httpx_mock, _rows(1, 50), "51")
    _list_page(httpx_mock, _rows(51, 1), "51", offset=50)
    fn = await get_tool(mcp, "get_databases")
    result = await fn()
    assert result["data"]["count"] == 51


async def test_get_databases_raises_the_api_reason(httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(status_code=403, json={"message": "Forbidden"})
    fn = await get_tool(mcp, "get_databases")
    with pytest.raises(ToolError, match="Could not list data sources: HTTP 403: Forbidden"):
        await fn()


# ── get_database_id ─────────────────────────────────────────────────────

async def test_get_database_id_returns_only_the_exact_name(
        httpx_mock: HTTPXMock, test_env, mcp):
    """The API's name filter is a contains match; the tool keeps the exact one."""
    rows = [{"id": 1, "friendlyDatabaseName": "Sales"},
            {"id": 2, "friendlyDatabaseName": "Sales Archive"},
            {"id": 3, "friendlyDatabaseName": "sales"}]
    _list_page(httpx_mock, rows, 3, friendlyDatabaseName="Sales")
    fn = await get_tool(mcp, "get_database_id")
    result = await fn(database_name="Sales")
    assert result["data"] == {"databases": [rows[0]], "count": 1}


async def test_get_database_id_falls_back_to_a_case_insensitive_match(
        httpx_mock: HTTPXMock, test_env, mcp):
    rows = [{"id": 1, "friendlyDatabaseName": "Sales"},
            {"id": 2, "friendlyDatabaseName": "Sales Archive"}]
    _list_page(httpx_mock, rows, 2, friendlyDatabaseName="SALES")
    fn = await get_tool(mcp, "get_database_id")
    result = await fn(database_name="SALES")
    assert [r["id"] for r in result["data"]["databases"]] == [1]


async def test_get_database_id_finds_a_match_past_the_first_page(
        httpx_mock: HTTPXMock, test_env, mcp):
    _list_page(httpx_mock, _rows(1, 50, "Sales"), 51, friendlyDatabaseName="Sales")
    _list_page(httpx_mock, [{"id": 99, "friendlyDatabaseName": "Sales"}], 51,
               offset=50, friendlyDatabaseName="Sales")
    fn = await get_tool(mcp, "get_database_id")
    result = await fn(database_name="Sales")
    assert [r["id"] for r in result["data"]["databases"]] == [99]


async def test_get_database_id_returns_an_empty_list_for_no_match(
        httpx_mock: HTTPXMock, test_env, mcp):
    _list_page(httpx_mock, [{"id": 2, "friendlyDatabaseName": "Sales Archive"}], 1,
               friendlyDatabaseName="Sales")
    fn = await get_tool(mcp, "get_database_id")
    result = await fn(database_name="Sales")
    assert result["data"] == {"databases": [], "count": 0}


async def test_get_database_id_raises_the_api_reason(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(status_code=404)
    fn = await get_tool(mcp, "get_database_id")
    with pytest.raises(ToolError, match="Could not look up data source 'X': HTTP 404"):
        await fn(database_name="X")


# ── get_service_users ────────────────────────────────────────────────────────

def _user(i):
    return {"user": {"id": f"su-{i}", "display_name": f"SVC_{i}"}}


async def test_get_service_users_follows_the_cursor(
        httpx_mock: HTTPXMock, test_env, mcp):
    """A page can be empty while a cursor is still returned."""
    httpx_mock.add_response(url=SU, json={"users": [_user(1)], "contiguous_id": "c1"})
    httpx_mock.add_response(url=f"{SU}?contiguous_id=c1",
                            json={"users": [], "contiguous_id": "c2"})
    httpx_mock.add_response(url=f"{SU}?contiguous_id=c2", json={"users": [_user(2)]})
    fn = await get_tool(mcp, "get_service_users")
    result = await fn()
    assert result["data"] == {"users": [_user(1), _user(2)]}


async def test_get_service_users_refuses_a_repeated_cursor(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(url=SU, json={"users": [_user(1)], "contiguous_id": "c1"})
    httpx_mock.add_response(url=f"{SU}?contiguous_id=c1",
                            json={"users": [_user(2)], "contiguous_id": "c1"})
    fn = await get_tool(mcp, "get_service_users")
    with pytest.raises(ToolError, match="paging cursor it had already sent"):
        await fn()


async def test_get_service_users_refuses_a_cursor_cycle(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(url=SU, json={"users": [], "contiguous_id": "c1"})
    httpx_mock.add_response(url=f"{SU}?contiguous_id=c1",
                            json={"users": [], "contiguous_id": "c2"})
    httpx_mock.add_response(url=f"{SU}?contiguous_id=c2",
                            json={"users": [], "contiguous_id": "c1"})
    fn = await get_tool(mcp, "get_service_users")
    with pytest.raises(ToolError, match="paging cursor it had already sent"):
        await fn()


async def test_get_service_users_refuses_a_body_without_users(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(url=SU, content=b"<html>OK</html>")
    fn = await get_tool(mcp, "get_service_users")
    with pytest.raises(ToolError, match="didn't return a service user list"):
        await fn()


async def test_get_service_users_raises_the_api_reason(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(url=SU, status_code=400,
                            json={"message": "Malformed contiguous id"})
    fn = await get_tool(mcp, "get_service_users")
    with pytest.raises(ToolError, match="HTTP 400: Malformed contiguous id"):
        await fn()


# ── get_database / get_database_status ──────────────────────────────────────

SF_STORED = {"id": 42, "databaseType": "snowflake_external_functions",
             "serviceUserID": "su-1", "warehouseName": "WH",
             "snowflakeRole": "ALTR_ROLE", "inProgress": 0}
DBX_STORED = {"id": 7, "databaseType": "databricks",
              "databricksServicePrincipalId": SP, "inProgress": 0}


def _stored(httpx_mock, record):
    httpx_mock.add_response(
        method="GET", json={"data": record, "success": True})


def _bodies(httpx_mock):
    return [(r.method, r.url.path, json.loads(r.content) if r.content else None)
            for r in httpx_mock.get_requests()]


async def test_get_database_reads_one_data_source(
        httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, SF_STORED)
    fn = await get_tool(mcp, "get_database")
    result = await fn(database_id=42)
    assert result["data"]["data"]["warehouseName"] == "WH"
    assert httpx_mock.get_request().url.path == "/api/databases/42"


async def test_get_database_status_reads_the_status(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json={"data": {"isConnected": True}, "success": True})
    fn = await get_tool(mcp, "get_database_status")
    await fn(database_id=42)
    request = httpx_mock.get_request()
    assert (request.method, request.url.path) == ("GET", "/api/databases/42/status")


# ── create_database ──────────────────────────────────────────────────────────

async def test_create_database_matches_the_console(
        httpx_mock: HTTPXMock, test_env, mcp):
    """Snowflake through a service user, with the console's optional fields."""
    httpx_mock.add_response(status_code=201, json={"data": {"id": 99}, "success": True})
    fn = await get_tool(mcp, "create_database")
    await fn(friendly_database_name="Prod", database_name="PROD_DB",
             service_user_id="su-1", max_number_of_connections=10,
             warehouse_name="WH", snowflake_role="ALTR_ROLE")
    assert _bodies(httpx_mock) == [("POST", "/api/databases", {
        "friendlyDatabaseName": "Prod", "databaseName": "PROD_DB",
        "databaseType": "snowflake_external_functions",
        "serviceUserID": "su-1", "maxNumberOfConnections": 10,
        "warehouseName": "WH", "snowflakeRole": "ALTR_ROLE"})]


async def test_create_database_sends_only_what_is_given(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(status_code=201, json={"data": {"id": 99}, "success": True})
    fn = await get_tool(mcp, "create_database")
    await fn(friendly_database_name="Prod", database_name="PROD_DB",
             service_user_id="su-1")
    assert _bodies(httpx_mock)[0][2] == {
        "friendlyDatabaseName": "Prod", "databaseName": "PROD_DB",
        "databaseType": "snowflake_external_functions", "serviceUserID": "su-1"}


async def test_create_database_takes_no_password_auth(mcp):
    """The console connects Snowflake through a service user only."""
    tool = await mcp.get_tool("create_database")
    params = set(tool.parameters["properties"])
    assert not params & {"database_type", "database_username",
                         "database_password", "hostname", "database_port"}
    assert "service_user_id" in tool.parameters["required"]


# ── create_databricks_database ───────────────────────────────────────────────

async def test_create_databricks_database_matches_the_console(
        httpx_mock: HTTPXMock, test_env, mcp):
    """Service principal and OAuth secret; no cluster means serverless."""
    httpx_mock.add_response(status_code=201, json={"data": {"id": 55}, "success": True})
    fn = await get_tool(mcp, "create_databricks_database")
    await fn(friendly_database_name="DBX", hostname=HOST,
             databricks_service_principal_id=SP, oauth_secret="s3cret")
    assert _bodies(httpx_mock) == [("POST", "/api/databases", {
        "friendlyDatabaseName": "DBX", "databaseType": "databricks",
        "hostname": HOST, "databricksServicePrincipalId": SP,
        "databasePassword": "s3cret"})]


async def test_create_databricks_database_with_a_cluster(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(status_code=201, json={"data": {"id": 55}, "success": True})
    fn = await get_tool(mcp, "create_databricks_database")
    await fn(friendly_database_name="DBX", hostname=HOST,
             databricks_service_principal_id=SP, oauth_secret="s3cret",
             databricks_cluster_id=" 0123-456789-abc ")
    assert _bodies(httpx_mock)[0][2]["databricksClusterId"] == "0123-456789-abc"


# ── update_database ──────────────────────────────────────────────────────────

async def test_update_database_rename_sends_only_the_name(
        httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, SF_STORED)
    httpx_mock.add_response(method="PATCH", json={"data": {}, "success": True})
    fn = await get_tool(mcp, "update_database")
    await fn(database_id=42, friendly_database_name="New")
    assert _bodies(httpx_mock)[1] == (
        "PATCH", "/api/databases/42", {"friendlyDatabaseName": "New"})


async def test_update_database_role_change_resends_the_credentials(
        httpx_mock: HTTPXMock, test_env, mcp):
    """The API needs the service user with a credential change; the warehouse goes too."""
    _stored(httpx_mock, SF_STORED)
    httpx_mock.add_response(method="PATCH", json={"data": {}, "success": True})
    fn = await get_tool(mcp, "update_database")
    await fn(database_id=42, snowflake_role="NEW_ROLE")
    assert _bodies(httpx_mock)[1][2] == {
        "snowflakeRole": "NEW_ROLE", "serviceUserID": "su-1", "warehouseName": "WH"}


async def test_update_database_fpe_location_goes_as_a_pair(
        httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, SF_STORED)
    httpx_mock.add_response(method="PATCH", json={"data": {}, "success": True})
    fn = await get_tool(mcp, "update_database")
    await fn(database_id=42, fpe_runtime_database="", fpe_runtime_schema="")
    assert _bodies(httpx_mock)[1][2] == {
        "fpeRuntimeDatabase": None, "fpeRuntimeSchema": None}


async def test_update_database_refuses_half_an_fpe_location(
        httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, SF_STORED)
    fn = await get_tool(mcp, "update_database")
    with pytest.raises(Exception, match="together"):
        await fn(database_id=42, fpe_runtime_database="DB")


async def test_update_database_refuses_the_other_platforms_settings(
        httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, DBX_STORED)
    fn = await get_tool(mcp, "update_database")
    with pytest.raises(Exception, match="warehouse_name can't be set on a Databricks"):
        await fn(database_id=7, warehouse_name="WH")


async def test_update_database_new_service_principal_needs_its_secret(
        httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, DBX_STORED)
    fn = await get_tool(mcp, "update_database")
    with pytest.raises(Exception, match="needs its oauth_secret"):
        await fn(database_id=7, databricks_service_principal_id=SP)


async def test_update_database_databricks_secret_rechecks_the_connection(
        httpx_mock: HTTPXMock, test_env, mcp):
    """As in the console, a new secret or cluster is followed by a status check."""
    _stored(httpx_mock, DBX_STORED)
    httpx_mock.add_response(method="PATCH", url=f"{BASE}/api/databases/7",
                            json={"data": {}, "success": True})
    httpx_mock.add_response(method="PATCH", url=f"{BASE}/api/databases/7/status",
                            json={"data": {}, "success": True})
    fn = await get_tool(mcp, "update_database")
    result = await fn(database_id=7, oauth_secret="new", databricks_cluster_id="")
    calls = _bodies(httpx_mock)
    assert calls[1] == ("PATCH", "/api/databases/7", {
        "databasePassword": "new", "databricksClusterId": None,
        "databricksServicePrincipalId": SP})
    assert calls[2][:2] == ("PATCH", "/api/databases/7/status")
    assert result["status_sync"]["success"] is True


async def test_update_database_cluster_change_alone_rechecks(
        httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, DBX_STORED)
    httpx_mock.add_response(method="PATCH", url=f"{BASE}/api/databases/7",
                            json={"data": {}, "success": True})
    httpx_mock.add_response(method="PATCH", url=f"{BASE}/api/databases/7/status",
                            json={"data": {}, "success": True})
    fn = await get_tool(mcp, "update_database")
    result = await fn(database_id=7, databricks_cluster_id="0123-abc")
    calls = _bodies(httpx_mock)
    assert calls[1] == ("PATCH", "/api/databases/7", {"databricksClusterId": "0123-abc"})
    assert calls[2][:2] == ("PATCH", "/api/databases/7/status")
    assert result["status_sync"]["success"] is True


async def test_update_database_refused_status_sync_keeps_the_update(
        httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, DBX_STORED)
    httpx_mock.add_response(method="PATCH", url=f"{BASE}/api/databases/7",
                            json={"data": {}, "success": True})
    httpx_mock.add_response(
        method="PATCH", url=f"{BASE}/api/databases/7/status", status_code=400,
        json={"success": False, "message": "A database status refresh is already in progress."})
    fn = await get_tool(mcp, "update_database")
    result = await fn(database_id=7, oauth_secret="new")
    assert result["success"] is True
    assert result["error"] is None
    assert result["status_sync"]["success"] is False
    assert result["status_sync"]["status_code"] == 400


async def test_update_database_new_service_principal_with_its_secret(
        httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, DBX_STORED)
    httpx_mock.add_response(method="PATCH", json={"data": {}, "success": True})
    httpx_mock.add_response(method="PATCH", json={"data": {}, "success": True})
    other = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
    fn = await get_tool(mcp, "update_database")
    await fn(database_id=7, databricks_service_principal_id=other,
             oauth_secret="new")
    assert _bodies(httpx_mock)[1][2] == {
        "databricksServicePrincipalId": other, "databasePassword": "new"}


async def test_update_database_secret_without_a_stored_principal_is_refused(
        httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, {"id": 7, "databaseType": "databricks"})
    fn = await get_tool(mcp, "update_database")
    with pytest.raises(Exception, match="no stored service principal"):
        await fn(database_id=7, oauth_secret="new")


async def test_update_database_failed_change_skips_the_connection_check(
        httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, DBX_STORED)
    httpx_mock.add_response(method="PATCH", status_code=400, json={
        "success": False, "message": "bad"})
    fn = await get_tool(mcp, "update_database")
    result = await fn(database_id=7, oauth_secret="new")
    assert [r.method for r in httpx_mock.get_requests()] == ["GET", "PATCH"]
    assert "status_sync" not in result


async def test_update_database_service_user_change_keeps_warehouse_and_role(
        httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, SF_STORED)
    httpx_mock.add_response(method="PATCH", json={"data": {}, "success": True})
    fn = await get_tool(mcp, "update_database")
    await fn(database_id=42, service_user_id="su-2")
    assert _bodies(httpx_mock)[1][2] == {
        "serviceUserID": "su-2", "warehouseName": "WH",
        "snowflakeRole": "ALTR_ROLE"}


async def test_update_database_refuses_databricks_settings_on_snowflake(
        httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, SF_STORED)
    fn = await get_tool(mcp, "update_database")
    with pytest.raises(Exception, match="oauth_secret can't be set on a Snowflake"):
        await fn(database_id=42, oauth_secret="x")


async def test_update_database_refuses_other_database_types(
        httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, {"id": 3, "databaseType": "mysql"})
    fn = await get_tool(mcp, "update_database")
    with pytest.raises(Exception, match="type mysql"):
        await fn(database_id=3, friendly_database_name="x")
    assert [r.method for r in httpx_mock.get_requests()] == ["GET"]


async def test_update_database_reinvoke(httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, SF_STORED)
    httpx_mock.add_response(method="PATCH", json={"data": {}, "success": True})
    fn = await get_tool(mcp, "update_database")
    await fn(database_id=42, reinvoke=True)
    assert _bodies(httpx_mock)[1][2] == {"reinvoke": True}


@pytest.mark.parametrize("kwargs, message", [
    ({"reinvoke": True, "friendly_database_name": "x"}, "no other setting"),
    ({}, "at least one setting"),
    ({"max_number_of_connections": 0}, "at least 1"),
])
async def test_update_database_refuses_bad_requests_before_calling(
        httpx_mock: HTTPXMock, test_env, mcp, kwargs, message):
    fn = await get_tool(mcp, "update_database")
    with pytest.raises(Exception, match=message):
        await fn(database_id=42, **kwargs)
    assert not httpx_mock.get_requests()


async def test_update_database_reinvoke_is_snowflake_only(
        httpx_mock: HTTPXMock, test_env, mcp):
    _stored(httpx_mock, DBX_STORED)
    fn = await get_tool(mcp, "update_database")
    with pytest.raises(Exception, match="Snowflake data sources only"):
        await fn(database_id=7, reinvoke=True)


async def test_update_database_reports_a_failed_read(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(status_code=404, json={
        "success": False, "message": "Database could not be found."})
    fn = await get_tool(mcp, "update_database")
    with pytest.raises(Exception, match="Could not read data source 42"):
        await fn(database_id=42, friendly_database_name="x")


async def test_disconnect_database_with_ignore_errors(
        httpx_mock: HTTPXMock, test_env, mcp):
    """disconnect_database forwards ignore_errors=True as a query param."""
    httpx_mock.add_response(status_code=204)
    fn = await get_tool(mcp, "disconnect_database")
    result = await fn(database_id=42, ignore_errors=True)
    assert result["success"] is True
    url = str(httpx_mock.get_request().url)
    # The wire key is camelCase; the value is the lowercase string "true"
    assert "ignoreErrors=true" in url


# ── trigger_database_status_sync ─────────────────────────────────────────────

async def test_trigger_database_status_sync_happy_path(
        httpx_mock: HTTPXMock, test_env, mcp):
    """trigger_database_status_sync returns {success, data, error}."""
    httpx_mock.add_response(json={"data": {"ok": True}, "success": True})
    fn = await get_tool(mcp, "trigger_database_status_sync")
    result = await fn(database_id=42)
    assert result["success"] is True
    assert result["error"] is None


# ── disconnect_database ──────────────────────────────────────────────────────

async def test_disconnect_database_happy_path(
        httpx_mock: HTTPXMock, test_env, mcp):
    """disconnect_database returns {success, data, error} on 204."""
    httpx_mock.add_response(status_code=204)
    fn = await get_tool(mcp, "disconnect_database")
    result = await fn(database_id=42)
    assert result["success"] is True
    assert result["error"] is None


# ── invalid JSON / 5xx retry ─────────────────────────────────────────────────

async def test_database_invalid_json_response(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(
        content=b"<html>Bad Gateway</html>",
        headers={"Content-Type": "text/html"},
    )
    fn = await get_tool(mcp, "get_databases")
    with pytest.raises(ToolError, match="The API didn't return a data source list."):
        await fn()


async def test_database_5xx_retry_exhaustion(
        httpx_mock: HTTPXMock, retry_env, mcp):
    httpx_mock.add_response(status_code=500)
    httpx_mock.add_response(status_code=500)
    fn = await get_tool(mcp, "get_databases")
    with pytest.raises(ToolError, match="Retry exhausted"):
        await fn()
