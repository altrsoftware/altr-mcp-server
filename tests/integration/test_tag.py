"""Integration tests for tag tools (altr_mcp/tools/tag.py)."""
import json
import re

import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pytest_httpx import HTTPXMock

from altr_mcp.tools.tag import register
from tests.integration.conftest import get_tool

REFUSED = (ToolError, ValueError)
TAGS = "https://api.live.altr.com/v1/tag/masking"
LIST_URL = re.compile(re.escape(TAGS) + r"/\?.*")
VALUES_URL = re.compile(r".*/v1/dis/tags/v2/tags/list\?.*")
DATABASES_URL = re.compile(r".*/api/databases\?.*")


@pytest.fixture
def mcp():
    _mcp = FastMCP("test")
    register(_mcp)
    return _mcp


def _sent(httpx_mock, method):
    return [r for r in httpx_mock.get_requests() if r.method == method]


# ── get_tags ────────────────────────────────────────────────────────────

async def test_get_tags_follows_the_cursor(httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(url=LIST_URL, json={
        "items": [{"tag_group_id": "a"}], "contiguous_id": "c1", "has_more": True})
    httpx_mock.add_response(url=LIST_URL, json={
        "items": [{"tag_group_id": "b"}], "contiguous_id": None, "has_more": False})
    result = await (await get_tool(mcp, "get_tags"))()
    assert [t["tag_group_id"] for t in result["data"]["items"]] == ["a", "b"]
    first, second = (r.url.params for r in httpx_mock.get_requests())
    assert "contiguous_id" not in first and second["contiguous_id"] == "c1"
    assert (first["limit"], first["sort_by"]) == ("50", "friendly_name")
    assert "database_type_enum" not in first


@pytest.mark.parametrize("platform, enum", [("snowflake", "9"), ("databricks", "24")])
async def test_get_tags_filters_by_platform_and_name(
        httpx_mock: HTTPXMock, test_env, mcp, platform, enum):
    httpx_mock.add_response(url=LIST_URL, json={"items": [], "contiguous_id": None})
    await (await get_tool(mcp, "get_tags"))(platform=platform, tag_name="PII")
    params = httpx_mock.get_request().url.params
    assert (params["database_type_enum"], params["tag_name"]) == (enum, "PII")
    assert "sort_by" not in params


async def test_get_tags_refuses_an_unknown_platform(test_env, mcp):
    with pytest.raises(REFUSED, match="snowflake"):
        await (await get_tool(mcp, "get_tags"))(platform="oracle")


async def test_get_tags_raises_on_a_failed_page(httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(url=LIST_URL, status_code=400, text="bad cursor")
    with pytest.raises(REFUSED, match="Could not list tags: HTTP 400: bad cursor"):
        await (await get_tool(mcp, "get_tags"))()


async def test_get_tags_stops_on_a_repeated_cursor(httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(url=LIST_URL, json={"items": [], "contiguous_id": "c"},
                            is_reusable=True)
    with pytest.raises(REFUSED, match="cursor it was just sent"):
        await (await get_tool(mcp, "get_tags"))()


# ── get_tag_values ──────────────────────────────────────────────────────

async def test_get_tag_values_pages_by_offset(httpx_mock: HTTPXMock, test_env, mcp):
    page = [{"tagValue": str(i)} for i in range(100)]
    httpx_mock.add_response(url=VALUES_URL, json={"tags": page, "totals": {"tagCount": 101}})
    httpx_mock.add_response(url=VALUES_URL, json={
        "tags": [{"tagValue": "last"}], "totals": {"tagCount": 101}})
    result = await (await get_tool(mcp, "get_tag_values"))(tag_name="PII")
    assert len(result["data"]["tags"]) == 101
    offsets = [r.url.params["offset"] for r in httpx_mock.get_requests()]
    assert offsets == ["0", "100"]
    assert httpx_mock.get_requests()[0].url.params["filter"] == "PII"


async def test_get_tag_values_reads_no_content_as_empty(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(url=VALUES_URL, status_code=204)
    result = await (await get_tool(mcp, "get_tag_values"))(tag_name="PII")
    assert result["data"] == {"tags": []}


async def test_get_tag_values_raises_on_failure(httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(url=VALUES_URL, status_code=404)
    with pytest.raises(REFUSED, match="Could not list tag values"):
        await (await get_tool(mcp, "get_tag_values"))(tag_name="PII")


# ── connect_tag ─────────────────────────────────────────────────────────

SNOWFLAKE_SOURCE = {"id": 11, "friendlyDatabaseName": "Sales",
                    "databaseName": "SALES_DB",
                    "databaseType": "snowflake_external_functions"}
DATABRICKS_SOURCE = {"id": 22, "friendlyDatabaseName": "Lake",
                     "databaseType": "databricks"}


def _sources(httpx_mock, *records):
    httpx_mock.add_response(
        url=DATABASES_URL, is_reusable=True,
        json={"success": True,
              "data": {"databases": list(records), "count": len(records)}})


def _connected(httpx_mock):
    httpx_mock.add_response(method="PUT", url=f"{TAGS}/", status_code=201)


async def test_connect_snowflake_tag(httpx_mock: HTTPXMock, test_env, mcp):
    _sources(httpx_mock, SNOWFLAKE_SOURCE, {**SNOWFLAKE_SOURCE, "friendlyDatabaseName": "Sales2"})
    _connected(httpx_mock)
    result = await (await get_tool(mcp, "connect_tag"))(
        data_source="Sales", tag_name="PII", schema_name="TAGS")
    assert result["data"]["platform"] == "snowflake"
    assert json.loads(_sent(httpx_mock, "PUT")[0].content) == {
        "database_id": 11, "database_name": "SALES_DB", "schema_name": "TAGS",
        "tag_name": "PII", "friendly_name": "PII",
        "masking": {"custom_role_provider": {"enabled": False},
                    "protection_type": "governed"}}


async def test_connect_snowflake_tag_in_another_database_with_fpe(
        httpx_mock: HTTPXMock, test_env, mcp):
    _sources(httpx_mock, SNOWFLAKE_SOURCE)
    _connected(httpx_mock)
    await (await get_tool(mcp, "connect_tag"))(
        data_source="Sales", tag_name="PII", schema_name="TAGS",
        tag_database="GOVERNANCE", protection_type="encryption-fpe-pushdown",
        encryption_fpe_options={"key_name": "k", "tweak_name": "t",
                                "alphabet": "numeric", "is_padded": True})
    body = json.loads(_sent(httpx_mock, "PUT")[0].content)
    assert body["database_name"] == "GOVERNANCE"
    assert body["masking"]["encryption_fpe_options"] == {
        "key_name": "k", "tweak_name": "t", "alphabet": "numeric",
        "is_padded": True, "fpe_runtime": "container"}


async def test_connect_databricks_governed_tag(httpx_mock: HTTPXMock, test_env, mcp):
    _sources(httpx_mock, DATABRICKS_SOURCE)
    _connected(httpx_mock)
    result = await (await get_tool(mcp, "connect_tag"))(data_source="Lake", tag_name="pii")
    assert result["data"]["platform"] == "databricks"
    assert json.loads(_sent(httpx_mock, "PUT")[0].content) == {
        "database_id": 22, "tag_name": "pii", "friendly_name": "pii",
        "masking": {"protection_type": "governed-pushdown"}}


@pytest.mark.parametrize("kwargs, match", [
    ({"schema_name": "S"}, "not schema_name"),
    ({"protection_type": "governed"}, "not protection_type"),
    ({"custom_role_provider_enabled": True}, "custom_role_provider_enabled"),
    ({"tag_database": "D"}, "not tag_database"),
    ({"encryption_fpe_options": {"key_name": "k"}}, "not encryption_fpe_options"),
])
async def test_connect_databricks_tag_refuses_snowflake_options(
        httpx_mock: HTTPXMock, test_env, mcp, kwargs, match):
    _sources(httpx_mock, DATABRICKS_SOURCE)
    with pytest.raises(REFUSED, match=match):
        await (await get_tool(mcp, "connect_tag"))(
            data_source="Lake", tag_name="pii", **kwargs)
    assert _sent(httpx_mock, "PUT") == []


@pytest.mark.parametrize("kwargs, match", [
    ({}, "schema_name is required"),
    ({"schema_name": "S", "protection_type": "masked"}, "protection_type must be"),
    ({"schema_name": "S", "protection_type": "encryption-fpe"},
     "encryption_fpe_options is required"),
    ({"schema_name": "S", "protection_type": "encryption-fpe",
      "encryption_fpe_options": {"key_name": "k", "tweak_name": "t",
                                 "alphabet": "hex"}}, "alphabet must be"),
    ({"schema_name": "S", "encryption_fpe_options": {"key_name": "k"}},
     "applies only to an FPE"),
    ({"schema_name": "S", "protection_type": "encryption-fpe",
      "encryption_fpe_options": {"key_name": "k", "alphabet": "numeric"}},
     "needs tweak_name"),
    ({"schema_name": "S", "protection_type": "encryption-fpe",
      "encryption_fpe_options": {"key_name": "k", "tweak_name": "t",
                                 "alphabet": "numeric", "fpe_run_time": "udf"}},
     "does not take fpe_run_time"),
])
async def test_connect_snowflake_tag_validates_options(
        httpx_mock: HTTPXMock, test_env, mcp, kwargs, match):
    _sources(httpx_mock, SNOWFLAKE_SOURCE)
    with pytest.raises(REFUSED, match=match):
        await (await get_tool(mcp, "connect_tag"))(
            data_source="Sales", tag_name="PII", **kwargs)


async def test_connect_tag_needs_an_exact_data_source(httpx_mock: HTTPXMock, test_env, mcp):
    _sources(httpx_mock, {**SNOWFLAKE_SOURCE, "friendlyDatabaseName": "Sales EU"})
    with pytest.raises(REFUSED, match="No Snowflake or Databricks data source is named"):
        await (await get_tool(mcp, "connect_tag"))(
            data_source="Sales", tag_name="PII", schema_name="S")


async def test_connect_tag_reads_every_page_for_the_exact_name(
        httpx_mock: HTTPXMock, test_env, mcp):
    near = {**SNOWFLAKE_SOURCE, "friendlyDatabaseName": "Sales EU"}
    httpx_mock.add_response(url=re.compile(r".*databaseType=snowflake.*offset=0.*"),
                            json={"success": True, "data": {"databases": [near],
                                                            "count": 2}})
    httpx_mock.add_response(url=re.compile(r".*databaseType=snowflake.*offset=1.*"),
                            json={"success": True, "data": {
                                "databases": [SNOWFLAKE_SOURCE], "count": 2}})
    httpx_mock.add_response(url=re.compile(r".*databaseType=databricks.*"),
                            json={"success": True, "data": {"databases": [], "count": 0}})
    _connected(httpx_mock)
    await (await get_tool(mcp, "connect_tag"))(
        data_source="Sales", tag_name="PII", schema_name="S")
    assert json.loads(_sent(httpx_mock, "PUT")[0].content)["database_id"] == 11


async def test_connect_tag_raises_when_the_data_source_lookup_fails(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(url=DATABASES_URL, status_code=403,
                            json={"message": "Forbidden"})
    with pytest.raises(
            REFUSED, match="Could not look up data source 'Sales': HTTP 403: Forbidden"):
        await (await get_tool(mcp, "connect_tag"))(
            data_source="Sales", tag_name="PII", schema_name="S")


async def test_connect_tag_raises_the_apis_refusal(httpx_mock: HTTPXMock, test_env, mcp):
    _sources(httpx_mock, DATABRICKS_SOURCE)
    httpx_mock.add_response(method="PUT", url=f"{TAGS}/", status_code=409,
                            text="test the connection first")
    with pytest.raises(REFUSED, match="Could not connect the tag: HTTP 409"):
        await (await get_tool(mcp, "connect_tag"))(data_source="Lake", tag_name="pii")


# ── other tools ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("ignore_errors, sent", [(False, "false"), (True, "true")])
async def test_disconnect_tag(httpx_mock: HTTPXMock, test_env, mcp, ignore_errors, sent):
    httpx_mock.add_response(
        method="DELETE", url=f"{TAGS}/tag/tg1?ignore_errors={sent}", status_code=202)
    result = await (await get_tool(mcp, "disconnect_tag"))(
        tag_group_id="tg1", ignore_errors=ignore_errors)
    assert result["success"] is True


async def test_disconnect_tag_by_details(httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(
        method="DELETE", url=f"{TAGS}/?ignore_errors=true", status_code=202)
    await (await get_tool(mcp, "disconnect_tag_by_details"))(
        database_id=22, database_name="metastore-1", schema_name="22",
        tag_name="pii", ignore_errors=True)
    assert json.loads(httpx_mock.get_request().content) == {
        "database_id": 22, "database_name": "metastore-1", "schema_name": "22",
        "tag_name": "pii"}


async def test_get_tag_details_by_group_id(httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(url=f"{TAGS}/tag/tg1", json={"item": {"tag_group_id": "tg1"}})
    result = await (await get_tool(mcp, "get_tag_details_by_group_id"))(tag_group_id="tg1")
    assert result["data"]["item"]["tag_group_id"] == "tg1"


async def test_get_tag_details(httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(
        url=f"{TAGS}/database/1/database-name/DB/tag-name/PII/schema-name/S"
            "?protection-type=governed",
        json={"item": {}})
    await (await get_tool(mcp, "get_tag_details"))(
        database_id=1, database_name="DB", tag_name="PII", schema_name="S",
        protection_type="governed")


@pytest.mark.parametrize("tool, kwargs", [
    ("get_tag_details_by_group_id", {"tag_group_id": "tg1"}),
    ("get_tag_details", {"database_id": 1, "database_name": "D",
                         "schema_name": "S", "tag_name": "PII"}),
])
async def test_tag_lookups_raise_the_apis_error(
        httpx_mock: HTTPXMock, test_env, mcp, tool, kwargs):
    httpx_mock.add_response(status_code=404, text="no such tag")
    with pytest.raises(REFUSED, match="Could not read the tag: HTTP 404"):
        await (await get_tool(mcp, tool))(**kwargs)


async def test_tag_paths_encode_each_segment(httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(
        url=f"{TAGS}/database/1/database-name/A%2FB/tag-name/P%23I/schema-name/S%3F",
        json={"item": {}})
    httpx_mock.add_response(
        method="DELETE", url=f"{TAGS}/tag/..%2Fx?ignore_errors=false", status_code=202)
    await (await get_tool(mcp, "get_tag_details"))(
        database_id=1, database_name="A/B", tag_name="P#I", schema_name="S?")
    await (await get_tool(mcp, "disconnect_tag"))(tag_group_id="../x")


async def test_update_tag_with_fpe(httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(method="PUT", url=f"{TAGS}/tag/tg1", status_code=204)
    await (await get_tool(mcp, "update_tag"))(
        tag_group_id="tg1", database_id=1, friendly_name="PII",
        protection_type="encryption-fpe", mask_data_type_list="VARCHAR",
        encryption_fpe_options={"key_name": "k", "tweak_name": "t",
                                "alphabet": "alphanumeric"})
    masking = json.loads(httpx_mock.get_request().content)["masking"]
    assert masking["mask_data_type_list"] == ["VARCHAR"]
    assert masking["encryption_fpe_options"]["fpe_runtime"] == "udf"


async def test_update_tag_requires_a_protection_type(mcp):
    required = (await mcp.get_tool("update_tag")).parameters["required"]
    assert "protection_type" in required


async def test_update_tag_refuses_an_unknown_protection_type(test_env, mcp):
    with pytest.raises(REFUSED, match="protection_type must be"):
        await (await get_tool(mcp, "update_tag"))(
            tag_group_id="tg1", database_id=1, friendly_name="PII",
            protection_type="tokenized")


async def test_tag_5xx_retry_exhaustion(httpx_mock: HTTPXMock, retry_env, mcp):
    httpx_mock.add_response(status_code=500)
    httpx_mock.add_response(status_code=500)
    with pytest.raises(REFUSED, match="Could not disconnect the tag: Retry exhausted"):
        await (await get_tool(mcp, "disconnect_tag"))(tag_group_id="tg1")


@pytest.mark.parametrize("tool, kwargs", [
    ("disconnect_tag", {"tag_group_id": "tg1"}),
    ("disconnect_tag_by_details", {"database_id": 1, "database_name": "D",
                                   "schema_name": "S", "tag_name": "PII"}),
    ("update_tag", {"tag_group_id": "tg1", "database_id": 1, "friendly_name": "PII",
                    "protection_type": "governed"}),
])
async def test_tag_writes_raise_the_apis_refusal(
        httpx_mock: HTTPXMock, test_env, mcp, tool, kwargs):
    httpx_mock.add_response(status_code=409, text="another change is pending")
    with pytest.raises(REFUSED, match="HTTP 409: another change is pending"):
        await (await get_tool(mcp, tool))(**kwargs)


FPE = {"key_name": "k", "tweak_name": "t", "alphabet": "numeric"}


@pytest.mark.parametrize("protection_type, runtime, sent", [
    ("encryption-fpe", None, "udf"),
    ("encryption-fpe", "container", "container"),
    ("encryption-fpe-pushdown", None, "container"),
    ("encryption-fpe-pushdown", "container", "container"),
])
async def test_connect_tag_sets_the_fpe_runtime_as_the_console_does(
        httpx_mock: HTTPXMock, test_env, mcp, protection_type, runtime, sent):
    _sources(httpx_mock, SNOWFLAKE_SOURCE)
    _connected(httpx_mock)
    options = {**FPE, **({"fpe_runtime": runtime} if runtime else {})}
    await (await get_tool(mcp, "connect_tag"))(
        data_source="Sales", tag_name="PII", schema_name="S",
        protection_type=protection_type, encryption_fpe_options=options)
    body = json.loads(_sent(httpx_mock, "PUT")[0].content)
    assert body["masking"]["encryption_fpe_options"]["fpe_runtime"] == sent


@pytest.mark.parametrize("protection_type, runtime, match", [
    ("encryption-fpe-pushdown", "udf", "only in the encryption container"),
    ("encryption-fpe", "lambda", r'fpe_runtime must be .*udf.* or .*container'),
])
async def test_fpe_runtime_is_refused_where_the_api_refuses_it(
        httpx_mock: HTTPXMock, test_env, mcp, protection_type, runtime, match):
    with pytest.raises(REFUSED, match=match):
        await (await get_tool(mcp, "update_tag"))(
            tag_group_id="tg1", database_id=1, friendly_name="PII",
            protection_type=protection_type,
            encryption_fpe_options={**FPE, "fpe_runtime": runtime})
