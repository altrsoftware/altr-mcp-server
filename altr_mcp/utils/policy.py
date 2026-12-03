from altr_mcp.models import POLICY_ERROR_AT_RUNTIME
from altr_mcp.utils import api
from altr_mcp.settings import get_settings
import urllib.parse

import structlog

logger = structlog.get_logger(__name__)

# Supported masks per (policy_type, database_type), fetched once per process.
_supported_masks: dict[tuple[str, str | None], frozenset[int]] = {}


def _encode(policy_id: str) -> str:
    return urllib.parse.quote(urllib.parse.unquote(policy_id), safe='')


def _policy_url(policy_id: str | None = None) -> str:
    url = f"{get_settings().altr_api_base_url}/v1/unified-policy/management/policy"
    return url if policy_id is None else f"{url}/{_encode(policy_id)}"


async def _drain(url: str, params: dict, auth, collect) -> dict | None:
    """Page through a listing, handing each page's data to collect.

    Returns the first failed response, or None once the listing ends.
    """
    params = dict(params)
    while True:
        page = await api.request("GET", url, auth, params)
        if page.get("success") is False:
            return page
        data = page.get("data") or {}
        collect(data)
        key = data.get("last_evaluated_key")
        if not key:
            return None
        if key == params.get("exclusive_start_key"):
            return {"success": False,
                    "message": "The API returned the paging key it was just sent."}
        params["exclusive_start_key"] = key


async def list_policies(params: dict, auth) -> dict:
    policies: list = []
    failed = await _drain(
        _policy_url(), params, auth,
        lambda data: policies.extend(data.get("policies") or []))
    return failed or {"data": {"policies": policies}}


async def get_policy(policy_id: str, auth) -> dict:
    return await api.request("GET", _policy_url(policy_id), auth, {})


async def list_rules(policy_id: str, auth) -> dict:
    """Every rule of a policy, grouped by rule_hash across all pages."""
    items: dict = {}

    def collect(data):
        for group, rules in (data.get("items") or {}).items():
            items.setdefault(group, []).extend(rules)

    failed = await _drain(f"{_policy_url(policy_id)}/rules", {}, auth, collect)
    return failed or {"data": {"items": items}}


async def get_rule(policy_id: str, rule_id: str, auth) -> dict:
    url = f"{_policy_url(policy_id)}/rules/{_encode(rule_id)}"
    return await api.request("GET", url, auth, {})


async def create_policy_with_rules(data: dict, auth) -> dict:
    return await api.request("POST", f"{_policy_url()}/withRules", auth, {}, data)


async def batch(policy_id: str, data: dict, auth) -> dict:
    """PATCH rules/batch: up to 99 rule PUTs and DELETEs, applied together."""
    url = f"{_policy_url(policy_id)}/rules/batch"
    return await api.request("PATCH", url, auth, {}, data)


async def delete_altr_policy(policy_id: str, auth, force: bool = False):
    params = {"force-delete": "true"} if force else {}
    return await api.request("DELETE", _policy_url(policy_id), auth, params)


async def _paginate_altr_user_groups_request(
        url: str, params: dict, auth) -> list:
    method = "GET"
    all_user_groups = []
    offset = 0

    while True:
        params_with_pagination = {**params, "offset": offset}
        temp_response = await api.request(
                method, url, auth, params_with_pagination)

        if not temp_response or not temp_response.get("success"):
            break

        user_groups = temp_response.get("data", {}).get("userGroups", [])
        if not user_groups:
            break

        all_user_groups.extend(
                [group["userGroupName"] for group in user_groups])

        # Check if we've fetched all items
        total_count = temp_response.get("data", {}).get("count", 0)
        if len(all_user_groups) >= total_count:
            break

        offset += len(user_groups)

    return all_user_groups


async def get_user_group_names(params: dict, auth) -> list:
    url = f"{get_settings().altr_altrnet_base_url}/api/userGroups"
    return await _paginate_altr_user_groups_request(url, params, auth)


async def delete_altr_rule(
        params: dict, auth, policy_id: str, rule_id: str) -> dict:
    decoded_policy_id = urllib.parse.unquote(policy_id)
    encoded_policy_id = urllib.parse.quote(decoded_policy_id, safe='')

    decoded_rule_id = urllib.parse.unquote(rule_id)
    encoded_rule_id = urllib.parse.quote(decoded_rule_id, safe='')

    url = (
        f"{get_settings().altr_api_base_url}"
        f"/v1/unified-policy/management/policy/"
        f"{encoded_policy_id}/rules/{encoded_rule_id}"
    )
    method = "DELETE"

    return await api.request(method, url, auth, {})


async def get_supported_masking_types(params: dict, auth) -> dict:
    url = (
        f"{get_settings().altr_api_base_url}"
        "/v1/unified-policy/management/policy/rules/supportedMaskingTypes"
    )
    return await api.request("GET", url, auth, params)


async def get_supported_masks(
        policy_type: str, auth,
        database_type: str | None = None) -> frozenset[int] | None:
    """Masks the API supports for a policy type, or None if the lookup fails.

    A successful answer is kept for the life of the process; a failure is not.
    """
    key = (policy_type, database_type)
    if key in _supported_masks:
        return _supported_masks[key]
    params = {"policy_type": policy_type}
    if database_type is not None:
        params["database_type"] = database_type
    response = await get_supported_masking_types(params, auth)
    reason = None
    try:
        masks = frozenset(
            int(item["masking_type"]) for item in response.get("data")
        ) - {POLICY_ERROR_AT_RUNTIME}
    except (KeyError, TypeError, ValueError) as e:
        masks = frozenset()
        reason = type(e).__name__
    if not masks:
        logger.warning(
            "supported_masks_unavailable",
            policy_type=policy_type, database_type=database_type,
            status_code=response.get("status_code"),
            message=response.get("message"), reason=reason)
        return None
    _supported_masks[key] = masks
    return masks


def forget_supported_masks() -> None:
    _supported_masks.clear()
