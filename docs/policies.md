# Policy Tools (11 tools)

Create and manage masking policies and their rules in ALTR. A masking policy names a [connected tag](tags.md); its rules say which roles see which mask for which values of the tag. These tools work the way the ALTR console does.

## How policies work

- **A policy needs a connected tag.** Connect the tag with `connect_tag` first, on Snowflake or Databricks. `create_policy` refuses a tag that isn't connected.
- **The tag decides the policy type**, as in the console:

  | Tag connected as | Policy |
  |---|---|
  | Snowflake, `governed` | Tag policy (`TAG#…`) |
  | Snowflake, `governed-pushdown` or `encryption-fpe-pushdown` | Pushdown policy (`PUSHDOWN#…`), Snowflake native masking |
  | Databricks governed tag | Pushdown policy (`PUSHDOWN#…`), Databricks native masking |

  A Databricks policy no longer names metastores (`database_ids`): the API refuses them, since Databricks column-mask policies are retired. A policy made that way before still lists its metastores in `metadata.metastores`.
- **One policy per tag name.** The name is case-sensitive: `pii` and `PII` are different tags and different policies.
- **ALTR applies every change in the background.** A policy is `PENDING` (or `PENDING_DISABLED`, `PENDING_DELETE`) while it does, then `SUCCESS`, `FAILED` or `DISABLED`. The API refuses any change to a pending policy, so `add_rules`, `update_rule`, `delete_rule` and `set_policy_active` check `get_policy` first and say to wait.
- **A rule** names a role, a masking level, and either one tag value or every value of the tag (`all_values: true`). Roles are ALTR user groups (`get_roles`) on Snowflake and Databricks workspace group names on Databricks. A role and value pair has one rule; to change it use `update_rule`, to move it to another role or value delete it and add a new one.
- **Thresholds** — alert or block when a role reads too often or outside a time window — apply only to Snowflake tag policies. The API refuses them on pushdown policies.
- **Users no rule covers** see NULL on the tagged columns.

## Masking levels

| Level | Name | Behavior |
|-------|------|----------|
| 10000 | No mask | Show raw value |
| 10001 | Full mask | Replace with `*` matching data length |
| 10002 | Email mask | Show domain only (e.g. `****@bank.com`) |
| 10003 | Show last four | e.g. `***-**-1234` |
| 10004 | Constant mask | `1` for numbers, `*` for strings, `1/1/2000` for dates |
| 10005 | Null | Replace with NULL |
| 10006 | Full mask hash | Replace with hashed value |
| 10007 | Email hash | Show domain, hash local part |
| 10008 | Show last four hash | Hash prefix, show last 4 |
| 10009 | Constant date | Replace with `12/31/9999` |

A policy accepts only some of these levels, depending on its type:

| Policy | Accepted levels |
|--------|-----------------|
| Tag (`TAG#…`) | 10000–10004 |
| Snowflake pushdown (`PUSHDOWN#…`) | 10000–10009. Number columns support 10000, 10004, 10005, 10006 and 10009; date and time columns support 10000, 10004, 10005 and 10009 |
| Databricks pushdown (`PUSHDOWN#…`) | 10000–10004 |
| Column (`COLUMN#…`) | 10000–10004 for text columns; 10000 and 10004 for number, date and time columns |

When a user matches several rules, the most permissive mask applies. On Databricks, Show last four counts as more permissive than Email mask, so it wins; on Snowflake, Email mask wins over Show last four.

The API stores any level on a tag or pushdown policy, but the policy can apply only these. So `create_policy`, `add_rules` and `update_rule` ask `get_supported_masking_types` for the policy's list, once per server run, and refuse any other level before writing. For a pushdown policy they look up where its tag is connected, and check against every platform it is on. If the lookup fails, the write goes ahead and the API decides. Column policies, and policies that still name Databricks metastores, are checked by the API itself.

The API also lists level 10010, "Policy error at runtime". It is what a policy returns when it cannot apply a level, not a level to choose, so the MCP never sends it and `get_supported_masking_types` leaves it out.

## Tool Summary

| Tool | Description |
|------|-------------|
| `get_policies` | List policies, of every type or one |
| `get_policy` | Get one policy with its status |
| `get_rules` | List a policy's rules |
| `get_roles` | List ALTR roles (user groups) for Snowflake rules |
| `get_supported_masking_types` | List the masking levels a policy type accepts |
| `create_policy` | Create a policy for a connected tag, with its rules |
| `add_rules` | Add up to 99 rules to a policy |
| `update_rule` | Change a rule's mask or thresholds |
| `set_policy_active` | Turn a policy off or back on |
| `delete_rule` | Remove a rule from a policy |
| `delete_policy` | Delete a policy and all its rules |

## Tool Details

### get_policies

List the policies in your organization, following every page. A failed page raises an error rather than returning a partial or empty list.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `policy_type` | str | no | `TAG`, `PUSHDOWN`, `COLUMN`, `ROW`, `IMPERSONATION`, `GRANT` or `OLTP`. Omit for every type |
| `sort_by` | str | no | `updated_at` (default) or `name` |
| `order_by` | str | no | `desc` (default) or `asc` |

Each policy has `policy_id`, `name` (the tag name for a tag or pushdown policy), `this_status`, and `metadata` with its roles, the tags it applies to (`affected_tags`) and any `error_message`.

---

### get_policy

Get one policy with its status. Use it to wait for a change to apply before the next one.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `policy_id` | str | yes | Raw policy ID from `get_policies`. Do not URL-encode |

---

### get_rules

List a policy's rules, following every page. `data.items` groups rules that share settings; a group is kept whole when the API splits it across pages.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `policy_id` | str | yes | Raw policy ID from `get_policies`. Do not URL-encode |

Each rule has `rule_id`, `role`, and `tag_value` or `tag_value_regex` (`"*"` means every value). Its settings are in `pending_rule_json` while ALTR applies them, then `success_rule_json`, or `failed_rule_json` if they failed. `masking_policy` there is a string.

---

### get_roles

List the ALTR roles (user groups) for Snowflake rules. A Databricks rule names a Databricks workspace group instead; this server can't list those yet.

---

### get_supported_masking_types

List the masking levels a policy type accepts.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `policy_type` | str | yes | `tag` (`TAG#` policies), `tag_pushdown` (`PUSHDOWN#` policies), or `column` |
| `database_type` | str | no | `snowflake` or `databricks`, for `tag_pushdown`. Pushdown policies accept fewer levels on Databricks |
| `field_id` | int | conditional | Column ID. Required for `column` |

---

### create_policy

Create a masking policy for a connected tag, with up to 99 rules, in one call (`POST /policy/withRules`), as the console does. The policy type comes from the tag (see [How policies work](#how-policies-work)).

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `tag` | str | yes | Connected tag name, exactly as `get_tags` lists it |
| `rules` | list[dict] or str | no | Up to 99 rules, or a JSON string of them. `add_rules` adds more later |
| `active` | bool | no | `false` creates the policy disabled. Default `true` |
| `platform` | str | conditional | `snowflake` or `databricks`, when the tag is connected on both |

Each rule:

| Key | Type | Required | Description |
|-----|------|----------|-------------|
| `role` | str | yes | Role name: `get_roles` on Snowflake, a workspace group on Databricks |
| `masking_policy` | int | yes | Masking level the policy accepts |
| `tag_value` | str | one of | One value of the tag, case-sensitive, up to 256 characters |
| `all_values` | bool | one of | `true` for every value of the tag |
| `access_rate_thresholds` | list[dict] | no | Snowflake tag policies only; see [update_rule](#update_rule) |
| `time_window_thresholds` | list[dict] | no | Snowflake tag policies only; see [update_rule](#update_rule) |

**Refused before any write:** a tag that isn't connected (or not on the given `platform`); a tag connected on both platforms without `platform`; more than 99 rules; a rule without exactly one of `tag_value` and `all_values`, or with a key it doesn't take; a level the policy can't apply; thresholds on a pushdown policy.

**Example:**
```python
create_policy(
    tag="PII",
    rules=[
        {"masking_policy": 10001, "role": "ANALYST", "tag_value": "SSN"},
        {"masking_policy": 10000, "role": "ADMIN", "all_values": True},
    ],
)
```

Returns `policy_type`, `platform`, `policy_id` and the new `rule_ids`. As in the console, a tag still connecting, or one that failed to connect, can get a policy; the result then carries a `warning`, and the policy applies once the tag does.

---

### add_rules

Add up to 99 rules to an existing policy in one batch, applied together. Each rule is as in [create_policy](#create_policy).

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `policy_id` | str | yes | Raw policy ID from `get_policies`. Do not URL-encode |
| `rules` | list[dict] or str | yes | Up to 99 rules, or a JSON string of them |

**Refused before any write**, besides the rule checks of `create_policy`: a pending policy; a rule for a role and value the policy already has, or one listed twice (the API would replace the existing rule, thresholds and all); more than 99 rules. Send more in a second call once the policy has applied the first.

---

### update_rule

Change a rule's masking level or thresholds. The tool reads the rule and sends it whole with the change, as the console does; settings left out keep their latest values, including a change still being applied. A rule's role and tag value can't change.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `policy_id` | str | yes | Raw policy ID from `get_policies`. Do not URL-encode |
| `rule_id` | str | yes | Raw rule ID from `get_rules`. Do not URL-encode |
| `masking_policy` | int | no | New masking level |
| `access_rate_thresholds` | list[dict] | no | Replaces the rule's access rate thresholds; `[]` removes them |
| `time_window_thresholds` | list[dict] | no | Replaces the rule's time window thresholds; `[]` removes them |

Thresholds apply only to Snowflake tag policies:

- `access_rate_thresholds`: each `{"access_rate_unit": "minute"|"hour"|"day"|"week"|"month", "access_rate_limit": <int>, "action": "ALERT"|"BLOCK"}`.
- `time_window_thresholds`: each `{"day": ["sunday", …, "saturday"], "start_time": {"hour": 0-23, "minute": 0-59}, "end_time": {…}, "timezone": "<IANA name>", "action": "ALERT"|"BLOCK"}`. 00:00 to 00:00 is all day.

Units and days are lowercase and actions uppercase, exactly; the API refuses anything else.

---

### set_policy_active

Turn a policy off or back on without deleting it — the console's Policy State switch. A disabled policy keeps its rules but doesn't mask.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `policy_id` | str | yes | Raw policy ID from `get_policies`. Do not URL-encode |
| `active` | bool | yes | `false` to disable, `true` to enable |

---

### delete_rule

Remove one rule from a policy, through the same batch call the console uses. The role then sees what the policy's other rules give it, or NULL. A rule with an active alert can't be deleted, and the policy must not be pending.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `policy_id` | str | yes | Raw policy ID containing the rule. Do not URL-encode |
| `rule_id` | str | yes | Raw rule ID to delete. Do not URL-encode |

---

### delete_policy

Delete a policy and all its rules. ALTR deletes it in the background. A policy with an active alert can't be deleted.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `policy_id` | str | yes | Raw policy ID from `get_policies`. Do not URL-encode |
| `force` | bool | no | Remove a `FAILED` Databricks pushdown policy or `FAILED` row policy from ALTR even if ALTR can't remove it from the database, as in the console's "Trouble deleting?" step. A pushdown policy counts as Databricks when it has metastores or its tag is connected on Databricks only. Try without it first |
