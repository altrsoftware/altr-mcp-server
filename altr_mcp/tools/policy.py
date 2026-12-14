import json
import urllib.parse

from fastmcp import FastMCP
from mcp.types import ToolAnnotations

from altr_mcp.models import (
    MASKING_LEVELS,
    AccessRateThreshold,
    MaskingRule,
    TimeWindowThreshold,
    POLICY_ERROR_AT_RUNTIME,
    validate_access_rate_thresholds,
    validate_masking_rules,
    validate_time_window_thresholds,
)
from altr_mcp.settings import get_settings
from altr_mcp.utils import policy
from altr_mcp.utils import tag as tag_api
from altr_mcp.utils.logging import log_tool

MAX_RULES = 99
POLICY_TYPES = ("TAG", "PUSHDOWN", "COLUMN", "IMPERSONATION", "GRANT", "ROW", "OLTP")
# The API's name for a row access policy.
ROW = "DB"
SORT_BY = ("updated_at", "name")
ORDER_BY = ("desc", "asc")
# A write is refused until the policy's last change has applied.
SETTLED = ("SUCCESS", "FAILED", "DISABLED")
PUSHDOWN_PROTECTION = ("governed-pushdown", "encryption-fpe-pushdown")
PLATFORMS = {tag_api.SNOWFLAKE: "snowflake", tag_api.DATABRICKS: "databricks"}


def _failure(response: dict) -> str:
    if "body" in response:
        body = (response.get("body") or "").strip()[:200]
        return f"HTTP {response.get('status_code')}" + (f": {body}" if body else "")
    return str(response.get("message"))


def _check(response, what: str) -> dict:
    if isinstance(response, dict) and response.get("success") is False:
        raise ValueError(f"Could not {what}: {_failure(response)}")
    return response or {}


def _kind(policy_id: str) -> str:
    return urllib.parse.unquote(policy_id).split("#", 1)[0]


def _is_policy_error_level(item) -> bool:
    try:
        return int(item["masking_type"]) == POLICY_ERROR_AT_RUNTIME
    except (KeyError, TypeError, ValueError):
        return False


def _parse_rules(rules) -> list[dict]:
    if isinstance(rules, str):
        try:
            rules = json.loads(rules)
        except ValueError as e:
            raise ValueError(f"rules is not valid JSON: {e}") from e
    error = validate_masking_rules(rules)
    if error:
        raise ValueError(error)
    rules = [MaskingRule.model_validate(rule).model_dump() for rule in rules]
    if len(rules) > MAX_RULES:
        raise ValueError(
            f"{len(rules)} rules is more than the {MAX_RULES} one call can "
            "apply. Send the rest in another add_rules call once the policy "
            "has applied these (get_policy shows SUCCESS).")
    return rules


def _rule_body(rule: dict) -> dict:
    """A rule as the console sends it: thresholds always present."""
    body = {
        "role": rule["role"],
        "masking_policy": int(rule["masking_policy"]),
        "access_rate_thresholds": rule.get("access_rate_thresholds") or [],
        "time_window_thresholds": rule.get("time_window_thresholds") or [],
    }
    if rule.get("all_values"):
        body["tag_value_regex"] = "*"
    else:
        body["tag_value"] = rule["tag_value"]
    return body


def _check_thresholds(kind: str, rules: list[dict]) -> None:
    if kind == "TAG":
        return
    if any(r["access_rate_thresholds"] or r["time_window_thresholds"] for r in rules):
        raise ValueError(
            "Access rate and time window thresholds apply only to a Snowflake "
            f"tag policy (TAG#), not a {kind}# policy.")


def _connected_platforms(items: list[dict]) -> dict[str, bool]:
    """Platform -> whether the tag is connected for pushdown there.

    A connection still pending or failed counts, as in the console's picker.
    """
    platforms: dict[str, bool] = {}
    for item in items:
        status = (item.get("masking_applied") or item.get("masking_pending")
                  or item.get("masking_failed"))
        platform = PLATFORMS.get(item.get("database_type_enum"))
        if status is None or platform is None:
            continue
        pushdown = status.get("protection_type") in PUSHDOWN_PROTECTION
        platforms[platform] = platforms.get(platform, False) or pushdown
    return platforms


async def _tag_items(tag_name: str) -> list[dict]:
    response = _check(
        await tag_api.list_tags({"tag_name": tag_name}, get_settings().auth),
        f"look up tag {tag_name!r}")
    return response.get("items") or []


async def _tag_connections(tag_name: str) -> dict[str, bool]:
    return _connected_platforms(await _tag_items(tag_name))


def _unready(items: list[dict], platform: str) -> list[str]:
    """States other than applied that the tag's connections on platform are in."""
    states = []
    for item in items:
        if PLATFORMS.get(item.get("database_type_enum")) != platform:
            continue
        if item.get("masking_failed"):
            error = (item["masking_failed"].get("error") or {}).get("message")
            states.append("failed to connect" + (f" ({error})" if error else ""))
        elif item.get("masking_pending"):
            states.append("still connecting")
    return states


def _on_databricks(record: dict) -> bool:
    """The console's test: metastores, or every affected tag on Databricks.

    A policy whose tag is connected nowhere, or also on Snowflake, is not.
    """
    metadata = record.get("metadata") or {}
    tags = metadata.get("affected_tags") or []
    return bool(metadata.get("metastores")) or (bool(tags) and all(
        isinstance(t, dict)
        and PLATFORMS.get(t.get("database_type_enum")) == "databricks"
        for t in tags))


async def _policy(policy_id: str) -> dict:
    response = _check(
        await policy.get_policy(policy_id, get_settings().auth),
        f"read policy {policy_id}")
    return response.get("data") or {}


def _check_settled(policy_id: str, record: dict) -> None:
    status = record.get("this_status")
    if status not in SETTLED:
        raise ValueError(
            f"Policy {policy_id} is {status}: ALTR is still applying its last "
            "change. Wait until get_policy shows SUCCESS, FAILED or DISABLED.")


async def _mask_scopes(policy_id: str, record: dict) -> list[tuple]:
    """(policy_type, database_type) pairs whose supported masks bound a rule.

    A column policy, and a policy on Databricks metastores, are checked by
    the API itself.
    """
    kind = _kind(policy_id)
    if kind == "TAG":
        return [("tag", None)]
    if kind != "PUSHDOWN" or (record.get("metadata") or {}).get("metastores"):
        return []
    platforms = await _tag_connections(record.get("name") or "")
    return [("tag_pushdown", platform) for platform in sorted(platforms)]


async def _check_masks(scopes: list[tuple], masks: list[int]) -> None:
    for policy_type, database_type in scopes:
        allowed = await policy.get_supported_masks(
            policy_type, get_settings().auth, database_type)
        if allowed is None:
            continue
        unsupported = sorted(set(masks) - allowed)
        if unsupported:
            where = "a tag policy" if policy_type == "tag" else (
                f"a {database_type} pushdown policy")
            raise ValueError(
                f"masking_policy {', '.join(map(str, unsupported))} is not "
                f"supported on {where}. Use one of "
                f"{', '.join(map(str, sorted(allowed)))}.")


def _rule_key(rule: dict) -> tuple:
    return (rule.get("role"), rule.get("tag_value"), rule.get("tag_value_regex"))


def _current(rule: dict) -> dict:
    """The rule's latest settings, as the console reads them."""
    for key in ("pending_rule_json", "failed_rule_json", "success_rule_json"):
        if rule.get(key):
            return rule[key]
    return {}


def register(mcp: FastMCP) -> None:

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_policies(
            policy_type: str | None = None,
            sort_by: str = "updated_at",
            order_by: str = "desc") -> dict:
        """List the policies in your ALTR organization.

        Each policy has its `policy_id` (prefixed by type: TAG#, PUSHDOWN#,
        COLUMN#, ...), `name` (the tag name for a tag or pushdown policy),
        `this_status` (PENDING while ALTR applies a change, then SUCCESS,
        FAILED or DISABLED) and `metadata` (roles, the tags it applies to,
        any error_message). Use `get_rules` for its rules.

        Args:
            policy_type: Optional filter: TAG, PUSHDOWN, COLUMN, ROW,
                IMPERSONATION, GRANT or OLTP. Omit it to list every type.
            sort_by: "updated_at" (default) or "name".
            order_by: "desc" (default) or "asc".
        """
        params: dict = {"sort_by": sort_by, "order_by": order_by}
        if sort_by not in SORT_BY:
            raise ValueError('sort_by must be "updated_at" or "name".')
        if order_by not in ORDER_BY:
            raise ValueError('order_by must be "desc" or "asc".')
        if policy_type is not None:
            policy_type = policy_type.upper()
            if policy_type not in POLICY_TYPES:
                raise ValueError(
                    f"policy_type must be one of {', '.join(POLICY_TYPES)}.")
            params["policy_type"] = ROW if policy_type == "ROW" else policy_type
        response = _check(
            await policy.list_policies(params, get_settings().auth),
            "list policies")
        return {"success": True, "data": response, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_policy(policy_id: str) -> dict:
        """Get one policy with its status.

        `this_status` is PENDING (or PENDING_DISABLED, PENDING_DELETE)
        while ALTR applies the last change, then SUCCESS, FAILED or
        DISABLED. A policy can't be changed while it is pending, so check
        this before a write that follows another. On FAILED,
        `metadata.error_message` says why.

        Args:
            policy_id: Raw policy ID from `get_policies`. Do not URL-encode.
        """
        response = _check(
            await policy.get_policy(policy_id, get_settings().auth),
            f"read policy {policy_id}")
        return {"success": True, "data": response, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_rules(policy_id: str) -> dict:
        """List a policy's rules: which roles see which mask for which tag values.

        `data.items` groups rules that share settings. Each rule has its
        `rule_id`, `role`, and `tag_value` or `tag_value_regex` ("*" means
        every value of the tag). Its settings are in `pending_rule_json`
        while ALTR applies them, then `success_rule_json`, or
        `failed_rule_json` if they failed; `masking_policy` there is a
        string.

        Args:
            policy_id: Raw policy ID from `get_policies`. Do not URL-encode.
        """
        response = _check(
            await policy.list_rules(policy_id, get_settings().auth),
            f"list the rules of policy {policy_id}")
        return {"success": True, "data": response, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_supported_masking_types(
            policy_type: str,
            database_type: str | None = None,
            field_id: int | None = None) -> dict:
        """List the masking levels a policy type accepts.

        `create_policy`, `add_rules` and `update_rule` check rules against
        this themselves. Level 10010 is left out: it is a system outcome,
        not a rule choice.

        Args:
            policy_type: "tag" (TAG# policies), "tag_pushdown" (PUSHDOWN#
                policies), or "column".
            database_type: "snowflake" or "databricks", for "tag_pushdown".
                Pushdown policies accept fewer levels on Databricks.
            field_id: Column ID. Required for policy_type "column".
        """
        settings = get_settings()
        params: dict = {"policy_type": policy_type}
        if database_type is not None:
            params["database_type"] = database_type
        if field_id is not None:
            params["field_id"] = field_id
        response = await policy.get_supported_masking_types(
            params, settings.auth)
        if isinstance(response.get("data"), list):
            response["data"] = [
                item for item in response["data"]
                if not _is_policy_error_level(item)]
        return {"success": True, "data": response, "error": None}

    @mcp.tool()
    @log_tool
    async def create_policy(
            tag: str,
            rules: str | list[dict] | None = None,
            active: bool = True,
            platform: str | None = None) -> dict:
        """Create a masking policy for a connected tag, with its rules, in one call.

        The tag must be connected first (`connect_tag`; `get_tags` lists
        connected tags). This works the policy type out from the tag, as
        the console does:
        - a Snowflake tag connected as "governed" gets a tag policy (TAG#);
        - a Snowflake tag connected for native masking ("governed-pushdown"
          or "encryption-fpe-pushdown") gets a pushdown policy (PUSHDOWN#);
        - a Databricks governed tag gets a pushdown policy (PUSHDOWN#).
        One policy per tag name; the name is case-sensitive.

        ALTR applies the policy in the background. Until it does, the
        policy can't be changed: `get_policy` shows PENDING, then SUCCESS
        or FAILED. Users the rules don't cover see NULL on tagged columns.

        Each rule is a dict:
        - role: role name (`get_roles` for Snowflake; a Databricks
          workspace group name for Databricks)
        - masking_policy: masking level (see below)
        - tag_value: one value of the tag, case-sensitive, OR
          all_values: true for every value of the tag
        - access_rate_thresholds, time_window_thresholds: optional alerts
          or blocks, Snowflake tag policies only (see `update_rule`)

        Masking levels: 10000 No mask, 10001 Full mask, 10002 Email mask,
        10003 Show last four, 10004 Constant mask, 10005 Null, 10006 Full
        mask hash, 10007 Email hash, 10008 Show last four hash, 10009
        Constant date. A tag policy and a Databricks pushdown policy accept
        10000-10004; a Snowflake pushdown policy accepts 10000-10009. Rules
        with a level the policy can't apply are refused. When a user
        matches several rules, the most permissive mask applies.

        Args:
            tag: Connected tag name, exactly as `get_tags` lists it.
            rules: Up to 99 rules, as a list or a JSON string. Optional;
                `add_rules` adds more later.
            active: False creates the policy disabled.
            platform: "snowflake" or "databricks", needed only when the
                tag is connected on both.
        """
        if platform not in (None, "snowflake", "databricks"):
            raise ValueError('platform must be "snowflake" or "databricks".')
        rules = _parse_rules(rules) if rules not in (None, [], "", "[]") else []
        items = await _tag_items(tag)
        platforms = _connected_platforms(items)
        if platform is not None:
            platforms = {k: v for k, v in platforms.items() if k == platform}
        if not platforms:
            where = f" on {platform}" if platform else ""
            raise ValueError(
                f"Tag {tag!r} is not connected to ALTR{where}. Connect it with "
                "connect_tag first; get_tags lists connected tags.")
        if len(platforms) > 1:
            raise ValueError(
                f"Tag {tag!r} is connected on Snowflake and Databricks. Pass "
                'platform="snowflake" or platform="databricks".')
        (chosen, pushdown), = platforms.items()
        kind = "PUSHDOWN" if chosen == "databricks" or pushdown else "TAG"

        bodies = [_rule_body(rule) for rule in rules]
        _check_thresholds(kind, bodies)
        scope = ("tag", None) if kind == "TAG" else ("tag_pushdown", chosen)
        await _check_masks([scope], [b["masking_policy"] for b in bodies])

        data = {
            "policy": {"identifier": tag, "type": kind.lower(), "active": active},
            "rules": bodies,
        }
        response = _check(
            await policy.create_policy_with_rules(data, get_settings().auth),
            "create the policy")
        result = {"policy_type": kind, "platform": chosen, **(response.get("data") or {})}
        unready = _unready(items, chosen)
        if unready:
            result["warning"] = (
                f"Tag {tag!r} {', '.join(sorted(set(unready)))} on {chosen}; the "
                "policy applies once the tag does. Check get_tags.")
        return {"success": True, "data": result, "error": None}

    @mcp.tool()
    @log_tool
    async def add_rules(policy_id: str, rules: str | list[dict]) -> dict:
        """Add up to 99 rules to an existing policy, applied together.

        Each rule is a dict as in `create_policy`: role, masking_policy,
        and tag_value or all_values: true; thresholds only on a Snowflake
        tag policy (TAG#). A rule for a role and tag value the policy
        already has is refused: use `update_rule` to change it.

        The policy must not be pending (`get_policy`): ALTR applies one
        change at a time. These rules apply in the background.

        Args:
            policy_id: Raw policy ID from `get_policies`. Do not URL-encode.
            rules: List of rule dicts, or a JSON string encoding such a list.
        """
        rules = _parse_rules(rules)
        record = await _policy(policy_id)
        _check_settled(policy_id, record)
        bodies = [_rule_body(rule) for rule in rules]
        _check_thresholds(_kind(policy_id), bodies)

        keys = [_rule_key(body) for body in bodies]
        repeated = {key for key in keys if keys.count(key) > 1}
        existing = _check(
            await policy.list_rules(policy_id, get_settings().auth),
            f"list the rules of policy {policy_id}")
        for group in ((existing.get("data") or {}).get("items") or {}).values():
            repeated |= {_rule_key(rule) for rule in group} & set(keys)
        if repeated:
            role, value, regex = sorted(repeated, key=str)[0]
            raise ValueError(
                f"Role {role!r} already has a rule for "
                f"{'every value' if regex else repr(value)} on this policy, or "
                "it is listed twice. Use update_rule to change an existing rule.")

        await _check_masks(
            await _mask_scopes(policy_id, record),
            [b["masking_policy"] for b in bodies])
        data = {"rules": [{"action": "PUT", "rule": body} for body in bodies]}
        response = _check(
            await policy.batch(policy_id, data, get_settings().auth),
            "add the rules")
        return {"success": True, "data": response, "error": None}

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=True))
    @log_tool
    async def delete_policy(policy_id: str, force: bool = False) -> dict:
        """Delete a policy and all its rules.

        Data the policy masked is no longer masked by it. Check its rules
        with `get_rules` first. A policy with an active alert can't be
        deleted. ALTR deletes it in the background.

        Args:
            policy_id: Raw policy ID from `get_policies`. Do not URL-encode.
            force: As in the console's "Trouble deleting?" step: removes a
                FAILED Databricks pushdown policy or FAILED row policy from
                ALTR even if ALTR can't remove it from the database. A
                pushdown policy is Databricks when it has metastores or its
                tag is connected on Databricks only. Try without it first.
        """
        if force:
            record = await _policy(policy_id)
            kind = _kind(policy_id)
            refusal = ("force applies only to a Databricks pushdown policy or a "
                       "row (DB#) policy, as in the console.")
            if kind not in (ROW, "PUSHDOWN"):
                raise ValueError(refusal)
            if record.get("this_status") != "FAILED":
                raise ValueError(
                    f"force applies only to a FAILED policy; this one is "
                    f"{record.get('this_status')}. Delete it without force.")
            if kind == "PUSHDOWN" and not _on_databricks(record):
                why = ("its tag is connected nowhere, so its platform is unknown"
                       if not (record.get("metadata") or {}).get("affected_tags")
                       else "its tag is not connected on Databricks only")
                raise ValueError(f"{refusal} This policy has no metastores and {why}.")
        response = _check(
            await policy.delete_altr_policy(policy_id, get_settings().auth, force),
            f"delete policy {policy_id}")
        return {"success": True, "data": response, "error": None}

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=True))
    @log_tool
    async def set_policy_active(policy_id: str, active: bool) -> dict:
        """Turn a policy off or back on without deleting it.

        The console's Policy State switch. A disabled policy keeps its
        rules but does not mask. ALTR applies the change in the background;
        `get_policy` shows DISABLED, or SUCCESS once it is on again.

        Args:
            policy_id: Raw policy ID from `get_policies`. Do not URL-encode.
            active: False to disable the policy, True to enable it.
        """
        record = await _policy(policy_id)
        _check_settled(policy_id, record)
        data = {"rules": [], "policy": {"active": active}}
        response = _check(
            await policy.batch(policy_id, data, get_settings().auth),
            f"{'enable' if active else 'disable'} the policy")
        return {"success": True, "data": response, "error": None}

    @mcp.tool()
    @log_tool
    async def update_rule(
            policy_id: str,
            rule_id: str,
            masking_policy: int | None = None,
            access_rate_thresholds: dict | list[dict] | None = None,
            time_window_thresholds: dict | list[dict] | None = None
            ) -> dict:
        """Change a rule's mask or thresholds.

        Settings you leave out keep their current values; pass [] to remove
        a rule's thresholds. A rule's role and tag value can't change:
        delete it and add a new one. The policy must not be pending
        (`get_policy`).

        Thresholds apply only to a Snowflake tag policy (TAG#):
        - access_rate_thresholds: each {access_rate_unit: minute|hour|day|
          week|month, access_rate_limit: int, action: ALERT|BLOCK}
        - time_window_thresholds: each {day: [sunday..saturday],
          start_time: {hour, minute}, end_time: {hour, minute}, timezone:
          IANA name, action: ALERT|BLOCK}; 00:00 to 00:00 is all day

        Args:
            policy_id: Raw policy ID from `get_policies`. Do not URL-encode.
            rule_id: Raw rule ID from `get_rules`. Do not URL-encode.
            masking_policy: New masking level (see `create_policy`).
            access_rate_thresholds: New access rate thresholds.
            time_window_thresholds: New time window thresholds.
        """
        if isinstance(access_rate_thresholds, dict):
            access_rate_thresholds = [access_rate_thresholds]
        if isinstance(time_window_thresholds, dict):
            time_window_thresholds = [time_window_thresholds]
        for error in (validate_access_rate_thresholds(access_rate_thresholds),
                      validate_time_window_thresholds(time_window_thresholds)):
            if error:
                raise ValueError(error)
        if access_rate_thresholds is not None:
            access_rate_thresholds = [
                AccessRateThreshold.model_validate(t).model_dump()
                for t in access_rate_thresholds]
        if time_window_thresholds is not None:
            time_window_thresholds = [
                TimeWindowThreshold.model_validate(t).model_dump()
                for t in time_window_thresholds]
        if masking_policy is not None and masking_policy not in MASKING_LEVELS:
            raise ValueError(
                f"masking_policy must be between {MASKING_LEVELS.start} "
                f"and {MASKING_LEVELS.stop - 1}.")
        if masking_policy is None and access_rate_thresholds is None \
                and time_window_thresholds is None:
            raise ValueError("No fields provided to update.")

        record = await _policy(policy_id)
        _check_settled(policy_id, record)
        rule = _check(
            await policy.get_rule(policy_id, rule_id, get_settings().auth),
            f"read rule {rule_id}").get("data") or {}
        current = _current(rule)
        if masking_policy is None and current.get("masking_policy") is None:
            raise ValueError(
                f"Rule {rule_id} has no masking level to keep; pass masking_policy.")
        body = {
            "role": rule.get("role"),
            "masking_policy": int(
                masking_policy if masking_policy is not None
                else current.get("masking_policy")),
            "access_rate_thresholds": (
                access_rate_thresholds if access_rate_thresholds is not None
                else current.get("access_rate_thresholds") or []),
            "time_window_thresholds": (
                time_window_thresholds if time_window_thresholds is not None
                else current.get("time_window_thresholds") or []),
        }
        for key in ("tag_value", "tag_value_regex"):
            if rule.get(key) is not None:
                body[key] = rule[key]
        _check_thresholds(_kind(policy_id), [body])
        if masking_policy is not None:
            await _check_masks(
                await _mask_scopes(policy_id, record), [masking_policy])

        data = {"rules": [{"action": "PUT", "rule": body}]}
        response = _check(
            await policy.batch(policy_id, data, get_settings().auth),
            "update the rule")
        return {"success": True, "data": response, "error": None}

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=True))
    @log_tool
    async def delete_rule(policy_id: str, rule_id: str) -> dict:
        """Remove one rule from a policy.

        The role then sees what the policy's other rules give it, or NULL.
        A rule with an active alert can't be deleted, and the policy must
        not be pending (`get_policy`). Use `get_rules` to find the rule_id.

        Args:
            policy_id: Raw policy ID containing the rule. Do not URL-encode.
            rule_id: Raw rule ID to delete. Do not URL-encode.
        """
        record = await _policy(policy_id)
        _check_settled(policy_id, record)
        data = {"rules": [{"action": "DELETE",
                           "rule_id": urllib.parse.unquote(rule_id)}]}
        response = _check(
            await policy.batch(policy_id, data, get_settings().auth),
            "delete the rule")
        return {"success": True, "data": response, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_roles() -> dict:
        """List the ALTR roles (user groups) for Snowflake rules.

        Role names are used in `create_policy`, `add_rules`. A Databricks
        rule names a Databricks workspace group instead.
        """
        settings = get_settings()
        user_group_names = await policy.get_user_group_names({}, settings.auth)
        return {"success": True, "data": user_group_names, "error": None}
