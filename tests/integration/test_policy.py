"""Integration tests for policy tools (altr_mcp/tools/policy.py)."""
import json
import re

import pytest
import structlog
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pytest_httpx import HTTPXMock
from structlog.testing import capture_logs

from altr_mcp.tools.policy import register
from altr_mcp.utils import policy as policy_utils
from tests.integration.conftest import get_tool

REFUSED = (ToolError, ValueError)
BASE = "https://api.live.altr.com/v1/unified-policy/management/policy"
SUPPORTED_URL = re.compile(r".*/policy/rules/supportedMaskingTypes\?.*")
TAGS_URL = re.compile(r".*/v1/tag/masking/\?.*")
LIST_URL = re.compile(re.escape(BASE) + r"\?.*")
TAG_MASKS = [10000, 10001, 10002, 10003, 10004, 10010]
SF_PUSHDOWN_MASKS = list(range(10000, 10011))
DBX_PUSHDOWN_MASKS = [10000, 10001, 10002, 10003, 10004, 10010]


@pytest.fixture
def mcp():
    _mcp = FastMCP("test")
    register(_mcp)
    return _mcp


def _masks(levels):
    return {"success": True, "data": [
        {"masking_type": level, "title": str(level)} for level in levels]}


def _supported(httpx_mock, policy_type, levels, database_type=None):
    query = rf"policy_type={policy_type}"
    if database_type:
        query = rf"(?=.*{query})(?=.*database_type={database_type})"
    httpx_mock.add_response(
        url=re.compile(r".*/supportedMaskingTypes\?" + query + ".*"),
        json=_masks(levels), is_optional=True, is_reusable=True)


@pytest.fixture(autouse=True)
def masks(httpx_mock: HTTPXMock):
    _supported(httpx_mock, "tag_pushdown", DBX_PUSHDOWN_MASKS, "databricks")
    _supported(httpx_mock, "tag_pushdown", SF_PUSHDOWN_MASKS, "snowflake")
    _supported(httpx_mock, "tag&", TAG_MASKS)
    _supported(httpx_mock, "tag$", TAG_MASKS)


def _encoded(policy_id):
    return policy_id.replace("#", "%23")


def _policy(httpx_mock, policy_id="TAG#p1", status="SUCCESS", name="PII", **extra):
    httpx_mock.add_response(
        method="GET", url=f"{BASE}/{_encoded(policy_id)}",
        json={"success": True, "data": {
            "policy_id": policy_id, "name": name, "this_status": status,
            "metadata": {}, **extra}},
        is_reusable=True)


def _rules(httpx_mock, policy_id="TAG#p1", items=None):
    httpx_mock.add_response(
        method="GET", url=f"{BASE}/{_encoded(policy_id)}/rules",
        json={"success": True, "data": {"items": items or {}, "count": 0}},
        is_optional=True, is_reusable=True)


def _tag(status="masking_applied", protection="governed", database_type=9):
    return {"tag_name": "PII", "database_type_enum": database_type,
            status: {"protection_type": protection}}


def _tags(httpx_mock, *items):
    httpx_mock.add_response(
        url=TAGS_URL, json={"items": list(items), "contiguous_id": None},
        is_reusable=True)


def _batch(httpx_mock, policy_id="TAG#p1"):
    httpx_mock.add_response(
        method="PATCH", url=f"{BASE}/{_encoded(policy_id)}/rules/batch",
        status_code=204)


def _sent(httpx_mock, method):
    return [json.loads(r.content) for r in httpx_mock.get_requests()
            if r.method == method]


def _lookups(httpx_mock):
    return [r for r in httpx_mock.get_requests()
            if "supportedMaskingTypes" in str(r.url)]


RULE = {"masking_policy": 10001, "role": "ANALYST", "tag_value": "SSN"}


# ── get_policies ────────────────────────────────────────────────────────

async def test_get_policies_lists_every_type_in_one_listing(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(url=LIST_URL, json={"success": True, "data": {
        "policies": [{"policy_id": "TAG#p1"}, {"policy_id": "DB#r1"}]}})
    result = await (await get_tool(mcp, "get_policies"))()
    assert [p["policy_id"] for p in result["data"]["data"]["policies"]] == [
        "TAG#p1", "DB#r1"]
    params = httpx_mock.get_requests()[0].url.params
    assert "policy_type" not in params
    assert (params["sort_by"], params["order_by"]) == ("updated_at", "desc")


@pytest.mark.parametrize("given, sent", [("row", "DB"), ("tag", "TAG"),
                                         ("PUSHDOWN", "PUSHDOWN")])
async def test_get_policies_sends_the_apis_type_name(
        httpx_mock: HTTPXMock, test_env, mcp, given, sent):
    httpx_mock.add_response(url=LIST_URL, json={"success": True, "data": {}})
    await (await get_tool(mcp, "get_policies"))(policy_type=given)
    assert httpx_mock.get_requests()[0].url.params["policy_type"] == sent


@pytest.mark.parametrize("kwargs", [{"policy_type": "COLUMNS"},
                                    {"sort_by": "status"}, {"order_by": "up"}])
async def test_get_policies_refuses_unknown_values(test_env, mcp, kwargs):
    with pytest.raises(REFUSED):
        await (await get_tool(mcp, "get_policies"))(**kwargs)


async def test_get_policies_joins_every_page(httpx_mock: HTTPXMock, test_env, mcp):
    key = {"policy_id": "TAG#p1", "sort_id": "s"}
    httpx_mock.add_response(url=LIST_URL, json={"success": True, "data": {
        "policies": [{"policy_id": "TAG#p1"}], "last_evaluated_key": key}})
    httpx_mock.add_response(url=LIST_URL, json={"success": True, "data": {
        "policies": [{"policy_id": "TAG#p2"}]}})
    result = await (await get_tool(mcp, "get_policies"))()
    assert len(result["data"]["data"]["policies"]) == 2
    second = httpx_mock.get_requests()[1].url.params["exclusive_start_key"]
    assert json.loads(second) == key


async def test_a_failed_first_page_is_an_error_not_an_empty_listing(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(url=LIST_URL, status_code=403, text="denied")
    with pytest.raises(REFUSED, match="Could not list policies: HTTP 403"):
        await (await get_tool(mcp, "get_policies"))()


async def test_a_repeated_paging_key_is_an_error(httpx_mock: HTTPXMock, test_env, mcp):
    page = {"success": True, "data": {"policies": [],
                                      "last_evaluated_key": {"policy_id": "x"}}}
    httpx_mock.add_response(url=LIST_URL, json=page, is_reusable=True)
    with pytest.raises(REFUSED, match="paging key"):
        await (await get_tool(mcp, "get_policies"))()


# ── get_policy / get_rules ──────────────────────────────────────────────

async def test_get_policy_returns_its_status(httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock, status="FAILED")
    result = await (await get_tool(mcp, "get_policy"))(policy_id="TAG#p1")
    assert result["data"]["data"]["this_status"] == "FAILED"


async def test_get_policy_raises_when_missing(httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(url=f"{BASE}/TAG%23nope", status_code=404)
    with pytest.raises(REFUSED, match="Could not read policy TAG#nope: HTTP 404"):
        await (await get_tool(mcp, "get_policy"))(policy_id="TAG#nope")


async def test_get_rules_keeps_a_group_split_across_pages(
        httpx_mock: HTTPXMock, test_env, mcp):
    url = f"{BASE}/TAG%23p1/rules"
    key = {"rule_id": "r1", "search_key": "k"}
    httpx_mock.add_response(url=url, json={"success": True, "data": {
        "items": {"h1": [{"rule_id": "r1"}]}, "last_evaluated_key": key}})
    httpx_mock.add_response(url=re.compile(re.escape(url) + r"\?.*"), json={
        "success": True, "data": {"items": {"h1": [{"rule_id": "r2"}],
                                            "h2": [{"rule_id": "r3"}]}}})
    result = await (await get_tool(mcp, "get_rules"))(policy_id="TAG#p1")
    items = result["data"]["data"]["items"]
    assert [r["rule_id"] for r in items["h1"]] == ["r1", "r2"]
    assert [r["rule_id"] for r in items["h2"]] == ["r3"]


async def test_get_rules_raises_on_a_failed_page(httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(url=f"{BASE}/TAG%23p1/rules", status_code=404)
    with pytest.raises(REFUSED, match="Could not list the rules"):
        await (await get_tool(mcp, "get_rules"))(policy_id="TAG#p1")


# ── create_policy ───────────────────────────────────────────────────────

def _created(httpx_mock):
    httpx_mock.add_response(
        method="POST", url=f"{BASE}/withRules",
        json={"success": True, "data": {"policy_id": "TAG#x", "rule_ids": ["r"]}})


@pytest.mark.parametrize("tag, kind, platform", [
    (_tag(), "TAG", "snowflake"),
    (_tag(protection="governed-pushdown"), "PUSHDOWN", "snowflake"),
    (_tag("masking_pending", "encryption-fpe-pushdown"), "PUSHDOWN", "snowflake"),
    (_tag(protection="governed-pushdown", database_type=24), "PUSHDOWN", "databricks"),
])
async def test_create_policy_takes_its_type_from_the_tag(
        httpx_mock: HTTPXMock, test_env, mcp, tag, kind, platform):
    _tags(httpx_mock, tag)
    _created(httpx_mock)
    result = await (await get_tool(mcp, "create_policy"))(tag="PII", rules=[RULE])
    assert (result["data"]["policy_type"], result["data"]["platform"]) == (kind, platform)
    assert result["data"]["policy_id"] == "TAG#x"
    body = _sent(httpx_mock, "POST")[0]
    assert body["policy"] == {"identifier": "PII", "type": kind.lower(), "active": True}
    assert "database_ids" not in body["policy"]
    assert body["rules"] == [{
        "role": "ANALYST", "masking_policy": 10001, "tag_value": "SSN",
        "access_rate_thresholds": [], "time_window_thresholds": []}]
    assert httpx_mock.get_requests()[0].url.params["tag_name"] == "PII"


async def test_create_policy_without_rules_and_disabled(
        httpx_mock: HTTPXMock, test_env, mcp):
    _tags(httpx_mock, _tag())
    _created(httpx_mock)
    await (await get_tool(mcp, "create_policy"))(tag="PII", active=False)
    body = _sent(httpx_mock, "POST")[0]
    assert body["rules"] == [] and body["policy"]["active"] is False


async def test_create_policy_sends_all_values_as_the_wildcard(
        httpx_mock: HTTPXMock, test_env, mcp):
    _tags(httpx_mock, _tag())
    _created(httpx_mock)
    await (await get_tool(mcp, "create_policy"))(tag="PII", rules=json.dumps([
        {"masking_policy": 10000, "role": "ADMIN", "all_values": True}]))
    rule = _sent(httpx_mock, "POST")[0]["rules"][0]
    assert rule["tag_value_regex"] == "*" and "tag_value" not in rule


@pytest.mark.parametrize("tag, warning", [
    (_tag("masking_pending"), "still connecting"),
    ({**_tag("masking_failed"), "masking_failed": {
        "protection_type": "governed", "error": {"message": "no such tag"}}},
     "failed to connect (no such tag)"),
])
async def test_create_policy_warns_when_the_tag_has_not_applied(
        httpx_mock: HTTPXMock, test_env, mcp, tag, warning):
    """As in the console, a pending or failed tag can still get a policy."""
    _tags(httpx_mock, tag)
    _created(httpx_mock)
    result = await (await get_tool(mcp, "create_policy"))(tag="PII")
    assert warning in result["data"]["warning"]


@pytest.mark.parametrize("others", [
    [], [{"tag_name": "PII", "database_type_enum": 9}],
    [_tag("masking_pending", database_type=24)]])
async def test_create_policy_has_no_warning_for_an_applied_tag(
        httpx_mock: HTTPXMock, test_env, mcp, others):
    """Unconnected entries and the other platform don't make a warning."""
    _tags(httpx_mock, _tag(), *others)
    _created(httpx_mock)
    result = await (await get_tool(mcp, "create_policy"))(
        tag="PII", platform="snowflake")
    assert "warning" not in result["data"]


async def test_create_policy_sends_thresholds_as_checked(
        httpx_mock: HTTPXMock, test_env, mcp):
    """Numbers given as strings go to the API as numbers."""
    _tags(httpx_mock, _tag())
    _created(httpx_mock)
    rule = {**RULE, "access_rate_thresholds": [
        {"access_rate_unit": "hour", "access_rate_limit": "5", "action": "ALERT"}],
        "time_window_thresholds": [{
            "day": ["monday"], "start_time": {"hour": "9", "minute": 0},
            "end_time": {"hour": 17, "minute": 0}, "timezone": "UTC",
            "action": "BLOCK"}]}
    await (await get_tool(mcp, "create_policy"))(tag="PII", rules=[rule])
    sent = _sent(httpx_mock, "POST")[0]["rules"][0]
    assert sent["access_rate_thresholds"][0]["access_rate_limit"] == 5
    assert sent["time_window_thresholds"][0]["start_time"] == {"hour": 9, "minute": 0}


async def test_create_policy_prefers_pushdown_when_a_tag_is_connected_both_ways(
        httpx_mock: HTTPXMock, test_env, mcp):
    """As the console's picker: any native-masking connection makes it pushdown."""
    _tags(httpx_mock, _tag(), _tag(protection="governed-pushdown"))
    _created(httpx_mock)
    result = await (await get_tool(mcp, "create_policy"))(tag="PII")
    assert result["data"]["policy_type"] == "PUSHDOWN"


async def test_create_policy_refuses_a_tag_that_is_not_connected(
        httpx_mock: HTTPXMock, test_env, mcp):
    _tags(httpx_mock, {"tag_name": "PII", "database_type_enum": 9})
    with pytest.raises(REFUSED, match="not connected to ALTR. Connect it"):
        await (await get_tool(mcp, "create_policy"))(tag="PII")
    assert _sent(httpx_mock, "POST") == []


async def test_create_policy_asks_which_platform_when_both_are_connected(
        httpx_mock: HTTPXMock, test_env, mcp):
    _tags(httpx_mock, _tag(), _tag(protection="governed-pushdown", database_type=24))
    fn = await get_tool(mcp, "create_policy")
    with pytest.raises(REFUSED, match="Snowflake and Databricks"):
        await fn(tag="PII")
    _created(httpx_mock)
    result = await fn(tag="PII", platform="databricks")
    assert result["data"]["policy_type"] == "PUSHDOWN"


async def test_create_policy_refuses_a_platform_the_tag_is_not_on(
        httpx_mock: HTTPXMock, test_env, mcp):
    _tags(httpx_mock, _tag())
    with pytest.raises(REFUSED, match="not connected to ALTR on databricks"):
        await (await get_tool(mcp, "create_policy"))(tag="PII", platform="databricks")


@pytest.mark.parametrize("tag, level, allowed", [
    (_tag(), 10005, False),
    (_tag(protection="governed-pushdown"), 10009, True),
    (_tag(protection="governed-pushdown", database_type=24), 10005, False),
])
async def test_create_policy_checks_masks_for_the_policy_it_makes(
        httpx_mock: HTTPXMock, test_env, mcp, tag, level, allowed):
    _tags(httpx_mock, tag)
    fn = await get_tool(mcp, "create_policy")
    rules = [{**RULE, "masking_policy": level}]
    if allowed:
        _created(httpx_mock)
        await fn(tag="PII", rules=rules)
    else:
        with pytest.raises(REFUSED, match=f"{level} is not supported"):
            await fn(tag="PII", rules=rules)


async def test_create_policy_refuses_thresholds_on_a_pushdown_policy(
        httpx_mock: HTTPXMock, test_env, mcp):
    _tags(httpx_mock, _tag(protection="governed-pushdown"))
    rule = {**RULE, "access_rate_thresholds": [
        {"access_rate_unit": "hour", "access_rate_limit": 5, "action": "ALERT"}]}
    with pytest.raises(REFUSED, match="only to a Snowflake tag policy"):
        await (await get_tool(mcp, "create_policy"))(tag="PII", rules=[rule])


async def test_create_policy_refuses_more_than_99_rules(test_env, mcp):
    rules = [{**RULE, "role": f"R{i}"} for i in range(100)]
    with pytest.raises(REFUSED, match="100 rules is more than the 99"):
        await (await get_tool(mcp, "create_policy"))(tag="PII", rules=rules)


async def test_create_policy_raises_the_apis_refusal(
        httpx_mock: HTTPXMock, test_env, mcp):
    _tags(httpx_mock, _tag())
    httpx_mock.add_response(method="POST", url=f"{BASE}/withRules",
                            status_code=409, text="This policy already exists.")
    with pytest.raises(REFUSED, match="HTTP 409: This policy already exists"):
        await (await get_tool(mcp, "create_policy"))(tag="PII")


# ── add_rules ───────────────────────────────────────────────────────────

async def test_add_rules_sends_one_batch_of_puts(httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock)
    _rules(httpx_mock)
    _batch(httpx_mock)
    rules = [RULE, {"masking_policy": 10003, "role": "ADMIN", "all_values": True}]
    result = await (await get_tool(mcp, "add_rules"))(policy_id="TAG#p1", rules=rules)
    assert result["success"] is True
    (body,) = _sent(httpx_mock, "PATCH")
    assert [item["action"] for item in body["rules"]] == ["PUT", "PUT"]
    assert body["rules"][1]["rule"]["tag_value_regex"] == "*"
    assert "policy" not in body


async def test_add_rules_refuses_a_rule_the_policy_already_has(
        httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock)
    _rules(httpx_mock, items={"h": [{"rule_id": "r1", "role": "ANALYST",
                                     "tag_value": "SSN"}]})
    with pytest.raises(REFUSED, match="'ANALYST' already has a rule for 'SSN'"):
        await (await get_tool(mcp, "add_rules"))(policy_id="TAG#p1", rules=[RULE])
    assert _sent(httpx_mock, "PATCH") == []


async def test_add_rules_refuses_a_rule_listed_twice(httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock)
    _rules(httpx_mock)
    with pytest.raises(REFUSED, match="listed twice"):
        await (await get_tool(mcp, "add_rules"))(policy_id="TAG#p1", rules=[RULE, RULE])


async def test_add_rules_waits_for_a_pending_policy(httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock, status="PENDING")
    with pytest.raises(REFUSED, match="is PENDING: ALTR is still applying"):
        await (await get_tool(mcp, "add_rules"))(policy_id="TAG#p1", rules=[RULE])


async def test_add_rules_refuses_more_than_99(test_env, mcp):
    rules = [{**RULE, "role": f"R{i}"} for i in range(100)]
    with pytest.raises(REFUSED, match="Send the rest in another add_rules call"):
        await (await get_tool(mcp, "add_rules"))(policy_id="TAG#p1", rules=rules)


@pytest.mark.parametrize("rules", [
    [{"masking_policy": 10001, "role": "A"}],
    [{"masking_policy": 10011, "role": "A", "tag_value": "V"}],
    "not json", {"role": "A"}])
async def test_add_rules_validates_input(test_env, mcp, rules):
    with pytest.raises(REFUSED):
        await (await get_tool(mcp, "add_rules"))(policy_id="TAG#p1", rules=rules)


async def test_add_rules_rejects_a_pushdown_mask_on_a_tag_policy(
        httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock)
    _rules(httpx_mock)
    with pytest.raises(REFUSED, match="10009 is not supported on a tag policy. "
                                      "Use one of 10000, 10001, 10002, 10003, 10004."):
        await (await get_tool(mcp, "add_rules"))(
            policy_id="TAG#p1", rules=[{**RULE, "masking_policy": 10009}])


@pytest.mark.parametrize("tags, level, refused", [
    ([_tag(protection="governed-pushdown", database_type=24)], 10006, True),
    ([_tag(protection="governed-pushdown")], 10009, False),
    ([_tag(protection="governed-pushdown"),
      _tag(protection="governed-pushdown", database_type=24)], 10009, True),
])
async def test_add_rules_checks_a_pushdown_policy_by_its_platform(
        httpx_mock: HTTPXMock, test_env, mcp, tags, level, refused):
    _policy(httpx_mock, "PUSHDOWN#p2")
    _rules(httpx_mock, "PUSHDOWN#p2")
    _tags(httpx_mock, *tags)
    fn = await get_tool(mcp, "add_rules")
    rules = [{**RULE, "masking_policy": level}]
    if refused:
        with pytest.raises(REFUSED, match="databricks pushdown policy"):
            await fn(policy_id="PUSHDOWN#p2", rules=rules)
    else:
        _batch(httpx_mock, "PUSHDOWN#p2")
        await fn(policy_id="PUSHDOWN#p2", rules=rules)


async def test_add_rules_leaves_a_metastore_policy_to_the_api(
        httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock, "PUSHDOWN#p3", metadata={"metastores": {"7": {}}})
    _rules(httpx_mock, "PUSHDOWN#p3")
    _batch(httpx_mock, "PUSHDOWN#p3")
    await (await get_tool(mcp, "add_rules"))(
        policy_id="PUSHDOWN#p3", rules=[{**RULE, "masking_policy": 10009}])
    assert _lookups(httpx_mock) == []


async def test_add_rules_refuses_thresholds_on_a_pushdown_policy(
        httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock, "PUSHDOWN#p2")
    rule = {**RULE, "time_window_thresholds": [{
        "day": ["monday"], "start_time": {"hour": 0, "minute": 0},
        "end_time": {"hour": 0, "minute": 0}, "timezone": "UTC", "action": "BLOCK"}]}
    with pytest.raises(REFUSED, match="not a PUSHDOWN# policy"):
        await (await get_tool(mcp, "add_rules"))(policy_id="PUSHDOWN#p2", rules=[rule])


async def test_add_rules_raises_the_apis_refusal(httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock)
    _rules(httpx_mock)
    httpx_mock.add_response(method="PATCH", status_code=400,
                            text="Cannot delete a policy/rule with an active alert.")
    with pytest.raises(REFUSED, match="Could not add the rules: HTTP 400"):
        await (await get_tool(mcp, "add_rules"))(policy_id="TAG#p1", rules=[RULE])


# ── update_rule ─────────────────────────────────────────────────────────

THRESHOLD = {"access_rate_unit": "day", "access_rate_limit": 10, "action": "BLOCK"}


def _rule(httpx_mock, rule_id="r1", policy_id="TAG#p1", **rule):
    httpx_mock.add_response(
        method="GET", url=f"{BASE}/{_encoded(policy_id)}/rules/{rule_id}",
        json={"success": True, "data": {"rule_id": rule_id, "role": "ANALYST",
                                        "tag_value": "SSN", **rule}})


async def test_update_rule_resends_the_whole_rule_with_the_change(
        httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock)
    _rule(httpx_mock, success_rule_json={
        "masking_policy": "10001", "access_rate_thresholds": [THRESHOLD],
        "time_window_thresholds": []})
    _batch(httpx_mock)
    await (await get_tool(mcp, "update_rule"))(
        policy_id="TAG#p1", rule_id="r1", masking_policy=10003)
    (body,) = _sent(httpx_mock, "PATCH")
    assert body["rules"] == [{"action": "PUT", "rule": {
        "role": "ANALYST", "tag_value": "SSN", "masking_policy": 10003,
        "access_rate_thresholds": [THRESHOLD], "time_window_thresholds": []}}]


async def test_update_rule_builds_on_a_pending_change(
        httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock)
    _rule(httpx_mock, tag_value=None, tag_value_regex="*",
          pending_rule_json={"masking_policy": "10004"},
          success_rule_json={"masking_policy": "10001"})
    _batch(httpx_mock)
    await (await get_tool(mcp, "update_rule"))(
        policy_id="TAG#p1", rule_id="r1", access_rate_thresholds=THRESHOLD)
    rule = _sent(httpx_mock, "PATCH")[0]["rules"][0]["rule"]
    assert rule["masking_policy"] == 10004
    assert rule["tag_value_regex"] == "*" and "tag_value" not in rule
    assert rule["access_rate_thresholds"] == [THRESHOLD]


async def test_update_rule_sends_thresholds_as_checked(
        httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock)
    _rule(httpx_mock, success_rule_json={"masking_policy": "10001"})
    _batch(httpx_mock)
    await (await get_tool(mcp, "update_rule"))(
        policy_id="TAG#p1", rule_id="r1",
        access_rate_thresholds={**THRESHOLD, "access_rate_limit": "10"})
    assert _sent(httpx_mock, "PATCH")[0]["rules"][0]["rule"][
        "access_rate_thresholds"] == [THRESHOLD]


async def test_update_rule_clears_thresholds_with_an_empty_list(
        httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock)
    _rule(httpx_mock, success_rule_json={
        "masking_policy": "10001", "access_rate_thresholds": [THRESHOLD]})
    _batch(httpx_mock)
    await (await get_tool(mcp, "update_rule"))(
        policy_id="TAG#p1", rule_id="r1", access_rate_thresholds=[])
    assert _sent(httpx_mock, "PATCH")[0]["rules"][0]["rule"][
        "access_rate_thresholds"] == []


async def test_update_rule_no_longer_takes_role_or_tag_value(test_env, mcp):
    with pytest.raises(Exception):
        await (await get_tool(mcp, "update_rule"))(
            policy_id="TAG#p1", rule_id="r1", role="ADMIN")


@pytest.mark.parametrize("kwargs, match", [
    ({}, "No fields provided"),
    ({"masking_policy": 10010}, "between 10000 and 10009"),
    ({"access_rate_thresholds": {"access_rate_unit": "HOUR"}}, "access_rate_unit"),
    ({"time_window_thresholds": [{"day": ["monday"]}]}, "start_time"),
])
async def test_update_rule_validates_input(test_env, mcp, kwargs, match):
    with pytest.raises(REFUSED, match=match):
        await (await get_tool(mcp, "update_rule"))(
            policy_id="TAG#p1", rule_id="r1", **kwargs)


async def test_update_rule_rejects_a_pushdown_mask_on_a_tag_policy(
        httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock)
    _rule(httpx_mock, success_rule_json={"masking_policy": "10001"})
    with pytest.raises(REFUSED, match="10009 is not supported"):
        await (await get_tool(mcp, "update_rule"))(
            policy_id="TAG#p1", rule_id="r1", masking_policy=10009)


async def test_update_rule_waits_for_a_pending_policy(
        httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock, status="PENDING_DELETE")
    with pytest.raises(REFUSED, match="PENDING_DELETE"):
        await (await get_tool(mcp, "update_rule"))(
            policy_id="TAG#p1", rule_id="r1", masking_policy=10003)


async def test_update_rule_needs_a_level_when_the_rule_has_none(
        httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock)
    _rule(httpx_mock)
    with pytest.raises(REFUSED, match="pass masking_policy"):
        await (await get_tool(mcp, "update_rule"))(
            policy_id="TAG#p1", rule_id="r1", access_rate_thresholds=[])


# ── set_policy_active / delete ──────────────────────────────────────────

@pytest.mark.parametrize("active", [True, False])
async def test_set_policy_active_sends_the_policy_state(
        httpx_mock: HTTPXMock, test_env, mcp, active):
    _policy(httpx_mock, status="DISABLED" if active else "SUCCESS")
    _batch(httpx_mock)
    await (await get_tool(mcp, "set_policy_active"))(policy_id="TAG#p1", active=active)
    assert _sent(httpx_mock, "PATCH") == [{"rules": [], "policy": {"active": active}}]


async def test_set_policy_active_waits_for_a_pending_policy(
        httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock, status="PENDING_DISABLED")
    with pytest.raises(REFUSED, match="PENDING_DISABLED"):
        await (await get_tool(mcp, "set_policy_active"))(policy_id="TAG#p1", active=True)


async def test_delete_policy(httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(method="DELETE", url=f"{BASE}/TAG%23p1", status_code=204)
    result = await (await get_tool(mcp, "delete_policy"))(policy_id="TAG#p1")
    assert result["success"] is True


DBX_TAG = {"tag_name": "PII", "database_type_enum": 24}
SF_TAG = {"tag_name": "PII", "database_type_enum": 9}


@pytest.mark.parametrize("policy_id, metadata", [
    ("PUSHDOWN#p2", {"affected_tags": [DBX_TAG]}),
    ("PUSHDOWN#p3", {"metastores": {"7": {}}, "affected_tags": []}),
    ("DB#r1", {}),
])
async def test_delete_policy_forces_a_failed_databricks_pushdown_or_row_policy(
        httpx_mock: HTTPXMock, test_env, mcp, policy_id, metadata):
    _policy(httpx_mock, policy_id, status="FAILED", metadata=metadata)
    httpx_mock.add_response(
        method="DELETE", url=f"{BASE}/{_encoded(policy_id)}?force-delete=true",
        status_code=204)
    await (await get_tool(mcp, "delete_policy"))(policy_id=policy_id, force=True)


@pytest.mark.parametrize("policy_id, status, affected, match", [
    ("TAG#p1", "FAILED", [], "only to a Databricks pushdown policy or a row"),
    ("PUSHDOWN#p2", "FAILED", [SF_TAG], "not connected on Databricks only"),
    ("PUSHDOWN#p2", "FAILED", [DBX_TAG, SF_TAG], "not connected on Databricks only"),
    # Connected nowhere: the console can't tell the platform and offers no force.
    ("PUSHDOWN#p2", "FAILED", [], "connected nowhere, so its platform is unknown"),
    ("PUSHDOWN#p2", "FAILED", ["PII"], "not connected on Databricks only"),
    ("DB#r1", "SUCCESS", [], "only to a FAILED policy; this one is SUCCESS"),
    ("PUSHDOWN#p2", "SUCCESS", [DBX_TAG], "only to a FAILED policy; this one is SUCCESS"),
])
async def test_delete_policy_refuses_force_where_the_console_does(
        httpx_mock: HTTPXMock, test_env, mcp, policy_id, status, affected, match):
    _policy(httpx_mock, policy_id, status=status, metadata={"affected_tags": affected})
    with pytest.raises(REFUSED, match=match):
        await (await get_tool(mcp, "delete_policy"))(policy_id=policy_id, force=True)


async def test_delete_policy_raises_the_apis_refusal(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(method="DELETE", url=f"{BASE}/TAG%23p1", status_code=400,
                            text="Cannot delete a policy/rule with an active alert.")
    with pytest.raises(REFUSED, match="Could not delete policy TAG#p1: HTTP 400"):
        await (await get_tool(mcp, "delete_policy"))(policy_id="TAG#p1")


async def test_delete_rule_sends_a_batch_delete(httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock)
    _batch(httpx_mock)
    result = await (await get_tool(mcp, "delete_rule"))(
        policy_id="TAG#p1", rule_id="TAG#p1#ROLE#x")
    assert result["success"] is True
    assert _sent(httpx_mock, "PATCH") == [
        {"rules": [{"action": "DELETE", "rule_id": "TAG#p1#ROLE#x"}]}]


async def test_delete_rule_decodes_an_encoded_rule_id(
        httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock)
    _batch(httpx_mock)
    await (await get_tool(mcp, "delete_rule"))(
        policy_id="TAG#p1", rule_id="TAG%23p1%23ROLE%23x")
    assert _sent(httpx_mock, "PATCH")[0]["rules"][0]["rule_id"] == "TAG#p1#ROLE#x"


async def test_delete_rule_waits_for_a_pending_policy(
        httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock, status="PENDING")
    with pytest.raises(REFUSED, match="still applying"):
        await (await get_tool(mcp, "delete_rule"))(policy_id="TAG#p1", rule_id="r1")


async def test_get_roles_happy_path(httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json={"success": True, "data": {
        "userGroups": [{"userGroupName": "ANALYST"}], "count": 1}})
    result = await (await get_tool(mcp, "get_roles"))()
    assert result["data"] == ["ANALYST"]


# ── supported masks ─────────────────────────────────────────────────────

async def test_supported_masks_are_fetched_once(httpx_mock: HTTPXMock, test_env, mcp):
    _policy(httpx_mock)
    _rules(httpx_mock)
    _rule(httpx_mock, success_rule_json={"masking_policy": "10001"})
    _batch(httpx_mock)
    _batch(httpx_mock)
    await (await get_tool(mcp, "add_rules"))(policy_id="TAG#p1", rules=[RULE])
    await (await get_tool(mcp, "update_rule"))(
        policy_id="TAG#p1", rule_id="r1", masking_policy=10003)
    assert len(_lookups(httpx_mock)) == 1


async def test_a_failed_lookup_is_not_cached_and_does_not_block(
        httpx_mock: HTTPXMock, test_env, mcp):
    """Without the supported set, the write goes ahead and the API decides."""
    httpx_mock.reset()
    httpx_mock.add_response(url=SUPPORTED_URL, status_code=403)
    httpx_mock.add_response(url=SUPPORTED_URL, json=_masks(TAG_MASKS))
    _policy(httpx_mock)
    _rules(httpx_mock)
    _batch(httpx_mock)
    fn = await get_tool(mcp, "add_rules")
    rule = [{**RULE, "masking_policy": 10009}]
    assert (await fn(policy_id="TAG#p1", rules=rule))["success"] is True
    with pytest.raises(REFUSED, match="not supported"):
        await fn(policy_id="TAG#p1", rules=rule)


@pytest.fixture
def policy_logs(monkeypatch):
    """Capture altr_mcp.utils.policy events; pin structlog so none are filtered."""
    saved_config = structlog.get_config().copy()
    structlog.reset_defaults()
    monkeypatch.setattr(policy_utils, "logger",
                        structlog.get_logger("altr_mcp.utils.policy"))
    with capture_logs() as logs:
        yield logs
    structlog.configure(**saved_config)


@pytest.mark.parametrize("lookup", [
    {"success": False}, {"data": []}, {"data": [{"masking_type": "x"}]},
    {"data": [{"title": "no level"}]}, {"data": {"masking_type": 10000}},
    {"data": [10000]}])
async def test_an_unusable_lookup_does_not_block(
        httpx_mock: HTTPXMock, test_env, policy_logs, lookup):
    httpx_mock.reset()
    httpx_mock.add_response(url=SUPPORTED_URL, json=lookup)
    auth = policy_utils.get_settings().auth
    assert await policy_utils.get_supported_masks("tag", auth) is None
    assert [e for e in policy_logs if e["event"] == "supported_masks_unavailable"]


@pytest.mark.parametrize("database_type", [None, "databricks"])
async def test_get_supported_masking_types_drops_the_policy_error_level(
        httpx_mock: HTTPXMock, test_env, mcp, database_type):
    kwargs = {"database_type": database_type} if database_type else {}
    result = await (await get_tool(mcp, "get_supported_masking_types"))(
        policy_type="tag_pushdown" if database_type else "tag", **kwargs)
    assert 10010 not in [i["masking_type"] for i in result["data"]["data"]]
