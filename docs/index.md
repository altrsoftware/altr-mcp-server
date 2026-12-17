title: ALTR MCP Server

# ALTR MCP Server Documentation

Tools for managing data security on the ALTR platform.

## Domains

- [Databases](databases.md) — Connect, manage, and monitor database connections (10 tools)
- [Tags](tags.md) — Connect Snowflake tags and Databricks governed tags for masking policies (8 tools)
- [Policies & Rules](policies.md) — Create masking policies with their per-role rules, turn them off and on, and check their status; includes `get_roles` and `get_supported_masking_types` (11 tools)
- [Classification](classification.md) — Run automated data classification scans and manage classifiers; includes Snowflake/Databricks GDLP, on-demand OLTP scans, findings tree navigation, human review decisions, report groups, and single-file scans (52 tools)
- [Access Management](access-management.md) — Create and manage Snowflake and OLTP access management policies (5 tools)
- [Access Requests](access-requests.md) — Review, approve and deny data access requests (4 tools)
- [Audits](audits.md) — Search sidecar, Snowflake query, and system audit logs (6 tools)
- [Audit Reports](audit-report.md) — Create, schedule, and review structured audit report definitions and instances (17 tools)
- [DAM Alerting](dam-alerting.md) — Create match and threshold alert rules over audit events; triage, comment on, and acknowledge the alerts they fire (10 tools)
- [Telemetry](telemetry.md) — Monitor agent and sidecar instance health (9 tools)
- [Sidecar Configuration](sidecar-config.md) — Manage agents, repos, sidecars, listeners, bindings, and tasks (38 tools)
- [Vault Tokenization](vault-tokenization.md) — Tokenize and detokenize values using ALTR vaulted tokenization (4 tools)
- [Critical Tokenization](critical-tokenization.md) — Tokenize and detokenize values using ALTR critical tokenization (4 tools)
- [Key Management](key-management.md) — Manage FPE encryption keys and tweaks (9 tools)

## Reference

- [Error Handling](error-handling.md) — Error types, retry behavior, and response structure
- [Logging](logging.md) — What is logged at each level, and which arguments are redacted
- [Releasing](releasing.md) — Tagging a release, what the publish workflow checks, and the `git` prerequisite for builds

## Common Patterns

All tools return structured responses:

```json
{"success": true, "data": {...}, "error": null}
```

On failure:

```json
{"success": false, "data": null, "error": "error message"}
```

Parameters that accept lists (rules, classifier names, audit filters) also accept JSON strings for CLI compatibility.

## Databricks Quick Reference

Databricks masking uses a connected governed tag, as on Snowflake:

1. `connect_tag(data_source="<Databricks data source>", tag_name="<governed tag key>")`, then wait for `get_tags` to show it applied
2. `create_policy(tag="<governed tag key>", rules=[...])`, which makes a pushdown policy

There is no `database_ids` argument: the API refuses metastores on new Databricks policies. See [Tags](tags.md) and [Policies & Rules](policies.md).
