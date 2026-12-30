"""Integration tests for audit tools (altr_mcp/tools/audit.py).

Tests the audit tools using pytest-httpx to mock HTTP responses.
Verifies the {success, data, error} response shape and parameter
passthrough for sidecar / query / system audit families.
"""
import json
import traceback

import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pytest_httpx import HTTPXMock
from structlog.testing import capture_logs

from altr_mcp.tools.audit import register
from tests.integration.conftest import get_tool


@pytest.fixture
def mcp():
    _mcp = FastMCP("test")
    register(_mcp)
    return _mcp


SEARCH_UUID = "search-uuid-1234"
SYSTEM_DONE = {"success": True, "data": {
    "token": "tok", "moreData": False, "data": []}}
SYSTEM_RUNNING = {"success": True, "data": {"token": "tok"}}


# ── search_audits ───────────────────────────────────────────────────────

async def test_search_audits_happy_path(httpx_mock: HTTPXMock, test_env, mcp):
    """search_audits returns {success, data, error} with search_uuid."""
    # POST /audits returns only search_uuid — no status field in real API
    httpx_mock.add_response(json={
        "search_uuid": SEARCH_UUID,
    })
    fn = await get_tool(mcp, "search_audits")
    result = await fn()
    assert result["success"] is True
    assert result["error"] is None
    assert "data" in result


async def test_search_audits_with_filters(
        httpx_mock: HTTPXMock, test_env, mcp):
    """search_audits passes filter params and returns search_uuid."""
    httpx_mock.add_response(json={
        "search_uuid": SEARCH_UUID,
    })
    fn = await get_tool(mcp, "search_audits")
    result = await fn(
        from_date_time="2025-01-01T00:00:00Z",
        to_date_time="2025-01-31T23:59:59Z",
        database_name=["MYDB"],
        limit=1000,
    )
    assert result["success"] is True
    assert result["error"] is None
    assert "data" in result


async def test_search_audits_normalizes_scalars_to_lists(
        httpx_mock: HTTPXMock, test_env, mcp):
    """Scalar list-typed filters are wrapped in single-element lists."""
    httpx_mock.add_response(json={"search_uuid": SEARCH_UUID})
    fn = await get_tool(mcp, "search_audits")
    result = await fn(
        offset=10,
        consuming_user="alice",
        consuming_user_email="alice@example.com",
        query_id="q-1",
        sidecar_id="sc-1",
        sidecar_instance_id="sci-1",
        table_name="employees",
        schema_name="public",
        column_name="ssn",
        statement_type="SELECT",
        statement_text_contains="SELECT",
        order_by="asc",
        sort_by="rows_accessed",
    )
    assert result["success"] is True
    # search_audits sends filters as query-string params (no body).
    url_str = str(httpx_mock.get_request().url)
    for key in (
        "consuming_user=alice",
        "consuming_user_email=alice%40example.com",
        "query_id=q-1",
        "sidecar_id=sc-1",
        "sidecar_instance_id=sci-1",
        "table_name=employees",
        "schema_name=public",
        "column_name=ssn",
        "statement_type=SELECT",
        "statement_text_contains=SELECT",
        "order_by=asc",
        "sort_by=rows_accessed",
        "offset=10",
    ):
        assert key in url_str


# ── get_audit_results ───────────────────────────────────────────────────

async def test_get_audit_results_happy_path(
        httpx_mock: HTTPXMock, test_env, mcp):
    """get_audit_results returns {success, data, error} with audit records."""
    # GET /audits/{search_uuid} returns audits array with real audit event
    # shape
    httpx_mock.add_response(json={
        "audits": [
            {
                "event_id": "evt-abc123",
                "event_name": "Query",
                "event_source": "sidecar",
                "event_time": "2025-01-15T10:30:00Z",
                "event_time_nano_seconds": 0,
                "event_version": "1.0",
                "org_id": "org-xyz",
                "tracking_id": "track-001",
                "configuration_version_id": "cfg-v1",
                "policy_version_id": "pol-v1",
                "client": {
                    "connection_id": "conn-001",
                    "connection_time": "2025-01-15T10:29:58Z",
                    "host": "10.0.0.1",
                    "port": 5432,
                    "application_name": "psql",
                },
                "sidecar": {
                    "id": "sc-001",
                    "instance_id": "sc-inst-001",
                    "version": "1.2.3",
                },
                "repo": {
                    "host": "db.example.com",
                    "name": "EMPLOYEES",
                    "port": 5432,
                    "type": "Postgres",
                },
                "user_identity": {
                    "repo_user": "dbuser",
                    "consuming_user": {
                        "username": "alice",
                        "email": "alice@example.com",
                        "user_groups": ["analysts"],
                    },
                },
                "statement_request": {
                    "statement": "SELECT * FROM employees",
                    "statement_type": "SELECT",
                    "applied_policy_result": {"block": False},
                    "applied_policies": [],
                    "scanned_columns": [],
                    "projected_columns": [],
                    "destinations": [],
                    "response": {
                        "success": True,
                        "execution_time": "0.023s",
                        "message": "",
                        "records": 42,
                        "bytes": 1024,
                    },
                },
            }
        ],
        "next_page_token": None,
    })
    fn = await get_tool(mcp, "get_audit_results")
    result = await fn(search_uuid=SEARCH_UUID)
    assert result["success"] is True
    assert result["error"] is None
    assert "data" in result


async def test_get_audit_results_with_pagination(
        httpx_mock: HTTPXMock, test_env, mcp):
    """get_audit_results passes pagination params."""
    httpx_mock.add_response(json={
        "audits": [],
        "next_page_token": None,
    })
    fn = await get_tool(mcp, "get_audit_results")
    result = await fn(
        search_uuid=SEARCH_UUID,
        limit=50,
        next_page_token=None,
    )
    assert result["success"] is True
    assert result["error"] is None


# ── search_query_audits ─────────────────────────────────────────────────

async def test_search_query_audits_happy_path(
        httpx_mock: HTTPXMock, test_env, mcp):
    """search_query_audits returns {success, data, error} with search_uuid."""
    httpx_mock.add_response(json={"search_uuid": SEARCH_UUID})
    fn = await get_tool(mcp, "search_query_audits")
    result = await fn()
    assert result["success"] is True
    assert result["error"] is None
    assert "data" in result


async def test_search_query_audits_with_all_filters(
        httpx_mock: HTTPXMock, test_env, mcp):
    """search_query_audits forwards every supported filter param."""
    httpx_mock.add_response(json={"search_uuid": SEARCH_UUID})
    fn = await get_tool(mcp, "search_query_audits")
    result = await fn(
        limit=100,
        offset=5,
        from_date_time="2025-01-01T00:00:00Z",
        to_date_time="2025-01-31T00:00:00Z",
        executing_role="ANALYST",
        executing_user="alice",
        query_id="q-1",
        policy_tag_name="PII",
        policy_tag_value="SSN",
        policy_column_database_name="DB",
        policy_column_schema_name="SCHEMA",
        policy_column_table_name="TBL",
        policy_column_name="COL",
        order_by="asc",
        sort_by="rows_accessed",
    )
    assert result["success"] is True
    url_str = str(httpx_mock.get_request().url)
    for key in (
        "limit=100",
        "offset=5",
        "executing_role=ANALYST",
        "executing_user=alice",
        "policy_tag_name=PII",
        "policy_tag_value=SSN",
        "policy_column_database_name=DB",
        "policy_column_table_name=TBL",
        "order_by=asc",
        "sort_by=rows_accessed",
    ):
        assert key in url_str


# ── get_query_audit_results ─────────────────────────────────────────────

async def test_get_query_audit_results_happy_path(
        httpx_mock: HTTPXMock, test_env, mcp):
    """get_query_audit_results returns {success, data, error} with rows."""
    httpx_mock.add_response(json={
        "query_audits": [],
        "next_page_token": None,
    })
    fn = await get_tool(mcp, "get_query_audit_results")
    result = await fn(search_uuid=SEARCH_UUID, limit=50)
    assert result["success"] is True
    assert result["error"] is None
    assert "data" in result


async def test_get_query_audit_results_with_pagination_token(
        httpx_mock: HTTPXMock, test_env, mcp):
    """get_query_audit_results forwards next_page_token."""
    httpx_mock.add_response(json={"query_audits": [], "next_page_token": None})
    fn = await get_tool(mcp, "get_query_audit_results")
    result = await fn(
        search_uuid=SEARCH_UUID,
        limit=10,
        next_page_token="page-2",
    )
    assert result["success"] is True
    request = httpx_mock.get_request()
    assert "next_page_token=page-2" in str(request.url)


# ── search_system_audits ────────────────────────────────────────────────

async def test_search_system_audits_happy_path(
        httpx_mock: HTTPXMock, test_env, mcp):
    """search_system_audits returns {success, data, error} with token."""
    httpx_mock.add_response(json=SYSTEM_DONE)
    fn = await get_tool(mcp, "search_system_audits")
    result = await fn(category="API Keys")
    assert result["success"] is True
    assert result["error"] is None
    assert "data" in result


async def test_search_system_audits_with_all_filters(
        httpx_mock: HTTPXMock, test_env, mcp):
    """search_system_audits forwards limit, offset, wait, from/to dates."""
    httpx_mock.add_response(status_code=202, json=SYSTEM_RUNNING)
    fn = await get_tool(mcp, "search_system_audits")
    result = await fn(
        category="Data Sources",
        limit=25,
        offset=0,
        wait=500,
        from_date_time="2025-01-01T00:00:00Z",
        to_date_time="2025-01-02T00:00:00Z",
    )
    assert result["success"] is True
    url_str = str(httpx_mock.get_request().url)
    # search_system_audits maps from_date_time → "from" and to_date_time → "to"
    for fragment in (
        "category=Data+Sources",
        "limit=25",
        "offset=0",
        "wait=500",
        "from=2025-01-01T00%3A00%3A00Z",
        "to=2025-01-02T00%3A00%3A00Z",
    ):
        assert fragment in url_str


# ── get_system_audit_results ────────────────────────────────────────────

async def test_get_system_audit_results_happy_path(
        httpx_mock: HTTPXMock, test_env, mcp):
    """get_system_audit_results returns {success, data, error}."""
    httpx_mock.add_response(json=SYSTEM_DONE)
    fn = await get_tool(mcp, "get_system_audit_results")
    result = await fn(token="some-token")
    assert result["success"] is True
    assert result["error"] is None
    assert "data" in result


async def test_get_system_audit_results_url_encodes_token(
        httpx_mock: HTTPXMock, test_env, mcp):
    """get_system_audit_results URL-encodes the token in the path."""
    httpx_mock.add_response(json=SYSTEM_DONE)
    fn = await get_tool(mcp, "get_system_audit_results")
    raw_token = "tok with spaces/and+slashes"
    result = await fn(token=raw_token)
    assert result["success"] is True
    request = httpx_mock.get_request()
    # The token must be URL-encoded in the path — spaces become %20,
    # slashes become %2F, plus signs become %2B
    assert "tok%20with%20spaces%2Fand%2Bslashes" in str(request.url)


# ── filter body ─────────────────────────────────────────────────────────

TIME_OF_DAY = {"op": "between", "dimension": "time_of_day",
               "between": {"start": "22:00", "end": "06:00"}}
DELETES = {"op": "in", "dimension": "statement_type",
           "list_value": ["DELETE", "DROP"]}


async def test_search_audits_sends_repo_name_and_the_filter_body(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json={"search_uuid": SEARCH_UUID})
    fn = await get_tool(mcp, "search_audits")
    tree = {"op": "and", "children": [DELETES, TIME_OF_DAY]}
    result = await fn(repo_name=["orders", "billing"], filter_tree=tree,
                      timezone="America/New_York")
    assert result["success"] is True
    request = httpx_mock.get_request()
    assert request.url.params.get_list("repo_name") == ["orders", "billing"]
    assert json.loads(request.content) == {
        "filter": tree, "timezone": "America/New_York"}


async def test_search_without_a_filter_sends_no_body(
        httpx_mock: HTTPXMock, test_env, mcp):
    """The API keeps its query-string-only behaviour when the body is absent."""
    httpx_mock.add_response(json={"search_uuid": SEARCH_UUID})
    fn = await get_tool(mcp, "search_audits")
    await fn(database_name="MYDB")
    assert httpx_mock.get_request().content == b""


async def test_search_query_audits_sends_the_filter_body(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json={"search_uuid": SEARCH_UUID})
    fn = await get_tool(mcp, "search_query_audits")
    result = await fn(filter_tree=json.dumps(DELETES))
    assert result["success"] is True
    assert json.loads(httpx_mock.get_request().content) == {"filter": DELETES}


@pytest.mark.parametrize("tool", ["search_audits", "search_query_audits"])
@pytest.mark.parametrize("args,message", [
    ({"filter_tree": TIME_OF_DAY}, "needs timezone"),
    ({"filter_tree": {"op": "or", "children": [DELETES, TIME_OF_DAY]}},
     "needs timezone"),
    ({"filter_tree": DELETES, "timezone": "UTC"}, "allowed only when"),
    ({"timezone": "UTC"}, "only with filter_tree"),
    ({"filter_tree": "not json"}, "not valid JSON"),
    ({"filter_tree": "[1, 2]"}, "must be a JSON object"),
])
async def test_searches_refuse_an_invalid_filter_body(
        httpx_mock: HTTPXMock, test_env, mcp, tool, args, message):
    fn = await get_tool(mcp, tool)
    with pytest.raises((ToolError, ValueError), match=message):
        await fn(**args)
    assert not httpx_mock.get_requests()


# ── filter values ───────────────────────────────────────────────────────

async def test_search_audits_trims_filter_values(
        httpx_mock: HTTPXMock, test_env, mcp):
    """The API matches the whole value, so a padded one matches nothing."""
    httpx_mock.add_response(json={"search_uuid": SEARCH_UUID})
    fn = await get_tool(mcp, "search_audits")
    await fn(consuming_user=" alice ", table_name=["orders ", "  "],
             schema_name="  ", repo_name=[" "],
             statement_text_contains=" FROM ")
    params = httpx_mock.get_request().url.params
    assert params.get_list("consuming_user") == ["alice"]
    assert params.get_list("table_name") == ["orders"]
    assert "schema_name" not in params
    assert "repo_name" not in params
    assert params["statement_text_contains"] == " FROM "


async def test_search_query_audits_trims_filter_values(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json={"search_uuid": SEARCH_UUID})
    fn = await get_tool(mcp, "search_query_audits")
    await fn(executing_user=" alice ", policy_tag_name=" ")
    params = httpx_mock.get_request().url.params
    assert params["executing_user"] == "alice"
    assert "policy_tag_name" not in params


# ── running and complete searches ───────────────────────────────────────

RESULT_TOOLS = [
    ("get_audit_results", {"search_uuid": SEARCH_UUID}, "audits"),
    ("get_query_audit_results", {"search_uuid": SEARCH_UUID}, "query_audits"),
]
SYSTEM_TOOLS = [
    ("search_system_audits", {"category": "Key Management"}),
    ("get_system_audit_results", {"token": "tok"}),
]


@pytest.mark.parametrize("rows", [None, []])
@pytest.mark.parametrize("tool,args,key", RESULT_TOOLS)
async def test_a_running_search_has_no_audit_list(
        httpx_mock: HTTPXMock, test_env, mcp, tool, args, key, rows):
    """The API's 202 body has no audits, like an empty result."""
    httpx_mock.add_response(status_code=202, json={key: rows})
    fn = await get_tool(mcp, tool)
    assert (await fn(**args))["data"] == {"status": "running"}


@pytest.mark.parametrize("tool,args,key", RESULT_TOOLS)
async def test_a_complete_search_keeps_the_api_body(
        httpx_mock: HTTPXMock, test_env, mcp, tool, args, key):
    httpx_mock.add_response(json={key: [], "next_page_token": "p2"})
    fn = await get_tool(mcp, tool)
    assert (await fn(**args))["data"] == {
        "status": "complete", key: [], "next_page_token": "p2"}


@pytest.mark.parametrize("tool,args", SYSTEM_TOOLS)
async def test_system_audits_report_their_status(
        httpx_mock: HTTPXMock, test_env, mcp, tool, args):
    fn = await get_tool(mcp, tool)
    httpx_mock.add_response(status_code=202, json=SYSTEM_RUNNING)
    assert (await fn(**args))["data"] == {"status": "running", **SYSTEM_RUNNING}
    httpx_mock.add_response(json=SYSTEM_DONE)
    assert (await fn(**args))["data"] == {"status": "complete", **SYSTEM_DONE}


@pytest.mark.parametrize("body", [
    {"text": "<html>sign in</html>"}, {"json": {"data": None}}, {"json": {}}])
@pytest.mark.parametrize(
    "tool,args", [t[:2] for t in RESULT_TOOLS] + SYSTEM_TOOLS)
async def test_a_200_without_an_audit_list_is_refused(
        httpx_mock: HTTPXMock, test_env, mcp, tool, args, body):
    httpx_mock.add_response(**body)
    fn = await get_tool(mcp, tool)
    with pytest.raises((ToolError, ValueError), match="didn't return an audit list"):
        await fn(**args)


@pytest.mark.parametrize("tool,path", [
    ("get_audit_results", "/v1/audits/a%2Fb%3Fc"),
    ("get_query_audit_results", "/v1/query-audits/results/a%2Fb%3Fc")])
async def test_the_search_uuid_is_url_encoded(
        httpx_mock: HTTPXMock, test_env, mcp, tool, path):
    httpx_mock.add_response(json={"audits": [], "query_audits": []})
    fn = await get_tool(mcp, tool)
    await fn(search_uuid="a/b?c")
    assert httpx_mock.get_request().url.raw_path.decode().endswith(path)


# ── error path ──────────────────────────────────────────────────────────

SEARCH_TOOLS = [("search_audits", {}), ("search_query_audits", {})]


@pytest.mark.parametrize("tool,args", SEARCH_TOOLS)
async def test_a_search_without_a_search_uuid_is_refused(
        httpx_mock: HTTPXMock, test_env, mcp, tool, args):
    httpx_mock.add_response(text="<html>sign in</html>")
    fn = await get_tool(mcp, tool)
    with pytest.raises((ToolError, ValueError), match="didn't return a search_uuid"):
        await fn(**args)


@pytest.mark.parametrize("tool,args,body", [
    *[(*t[:2], {"error": "limit is too big"}) for t in SEARCH_TOOLS + RESULT_TOOLS],
    *[(*t, {"success": False, "data": {"message": "limit is too big"}})
      for t in SYSTEM_TOOLS]])
async def test_a_failed_call_raises_the_api_reason(
        httpx_mock: HTTPXMock, test_env, mcp, tool, args, body):
    """Each API sends its reason under a different key."""
    httpx_mock.add_response(status_code=400, json=body)
    fn = await get_tool(mcp, tool)
    with pytest.raises((ToolError, ValueError), match="HTTP 400: limit is too big"):
        await fn(**args)


@pytest.mark.parametrize("kind,op", [("regex", "regex"), ("CIDR", "cidr")])
@pytest.mark.parametrize("tool,args", SEARCH_TOOLS)
async def test_a_rejected_search_term_is_not_quoted(
        httpx_mock: HTTPXMock, test_env, mcp, tool, args, kind, op):
    """The API's reason repeats the term, which the logs redact elsewhere."""
    httpx_mock.add_response(status_code=400, json={
        "error": f'filter: op "{op}": invalid {kind} "SECRET\n-123(": bad value'})
    fn = await get_tool(mcp, tool)
    tree = {"op": op, "dimension": "user", "string_value": "SECRET\n-123("}
    with capture_logs() as logs, \
            pytest.raises((ToolError, ValueError), match=f"invalid {kind}") as e:
        await fn(filter_tree=tree, **args)
    failed = [log for log in logs if log["event"] == "tool_failed"]
    assert len(failed) == 1
    # The traceback is logged with the event.
    seen = repr(failed) + "".join(traceback.format_exception(e.value))
    leaked = [part for part in ("SECRET", "-123") if part in seen]
    assert leaked == []
