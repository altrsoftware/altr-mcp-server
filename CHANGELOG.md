# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- `get_job_coverage` shows which tables a classification job classified,
  skipped or failed, and why, as the console's Not Classified section does.
- `get_collections` takes `name`, to find collections whose names contain
  it.
- `create_oltp_job` classifies Db2 repositories, with database, schema and
  table levels.
- `get_database` returns one data source's connection settings, and
  `get_database_status` its connection state and missing permissions, as
  the console's data source drawer and status column show them.

### Changed
- **Breaking:** `get_databases`, `get_database_id` and `get_service_users`
  raise a tool error (MCP `isError`) with the API's reason when the call
  fails, instead of returning success with the failure inside `data`.
  `get_databases` and `get_database_id` return `{databases, count}` in
  `data`, not the API's whole body (`data.data.databases`).
  `get_database_id` returns only the data sources with that exact name
  (or, if none, the same name in another case), not every name containing
  it. `get_service_users` returns `{users}` without `contiguous_id`.
  Migration: handle the tool error; read `data.databases` instead of
  `data.data.databases`, and `data.users` for service users.
- **Breaking:** `revoke_job_decisions` requires `database`, as the API
  does, and revokes the decision recorded at exactly the given scope.
  Migration: pass the database of the decision to revoke.
- **Breaking:** `list_altr_managed_classifiers` no longer takes `limit` and
  `contiguous_id`. The API ignores them and returns the whole collection.
  Migration: drop them.
- **Breaking:** `create_database` connects Snowflake through a service
  user, as the console does: `service_user_id` is required, and it takes
  `max_number_of_connections`, `warehouse_name` and `snowflake_role`.
  `database_type` and password auth (`database_username`,
  `database_password`, `hostname`, `database_port`) are gone, so it no
  longer connects OLTP databases. Migration: for Snowflake, create a
  Snowflake service user and pass its ID; connect database repositories
  with the sidecar tools (`create_sc_repo`).
- **Breaking:** `create_databricks_database` takes
  `databricks_service_principal_id`, `oauth_secret` and an optional
  `databricks_cluster_id` (serverless when omitted), as the console does.
  `database_name`, `database_username`, `database_password` and
  `service_user_id` are gone. Migration: pass the service principal's
  application ID and an OAuth secret.
- **Breaking:** `update_database` takes the settings the console's edit
  drawer changes, updates only Snowflake and Databricks data sources, and
  refuses another platform's settings. New:
  `fpe_runtime_database` and `fpe_runtime_schema` (together),
  `databricks_service_principal_id`, `oauth_secret` and
  `databricks_cluster_id`. Gone: `max_number_of_batches`,
  `connection_string`, `database_username`, `database_password`,
  `should_classify`, `data_usage_history` and `classification_type`.
  Changing the Snowflake service user, warehouse or role resends the other
  two from the stored values, and a new Databricks secret or cluster is
  followed by a connection check, as in the console. Migration: drop the
  removed arguments; pass `oauth_secret` instead of `database_password`
  for Databricks; manage database repositories with the sidecar tools.
- **Breaking:** the 17 key management, vault tokenization and critical
  tokenization tools raise the API's error instead of returning it inside
  a `success: true` result, as the policy and tag tools do since 0.12.0.
  `deactivate_key` and `deactivate_tweak` also fail for a version that is
  missing or already deactivated, where the API answers 204, and
  `critical_delete_tokens` fails when some tokens weren't deleted.
  Migration: handle the tool error (MCP `isError`) where you checked
  `data.success`, and treat "already deactivated" as done if you re-run
  deactivations.

### Fixed
- `get_databases` returned only the first 50 data sources, and
  `get_service_users` only the first page of service users. Both read
  every page now. `get_database_id` could miss a data source when more
  than 50 names contained the one asked for, and no longer does.
- `create_report_definition` and `update_report_definition` scoped by
  `database_ids` asked for 100 data sources a page, which the API refuses
  (it allows 50), so the call failed. They read the list 50 at a time now.
- `revoke_job_decisions` failed on every call: it sent its scope as query
  parameters, and the API reads it only from the request body.
- `get_classifiers`, `get_collection_classifiers` and
  `list_classifier_tags` describe `prefix` as the API applies it: a match
  anywhere in the name, ignoring case.
- `create_databricks_database` failed on every call: it never sent the
  service principal the API requires.
- Changing only the role or warehouse of a Snowflake data source failed:
  the API needs the service user with any credential change on a
  service-user data source. The tool now fills in the stored service user,
  warehouse and role that the change leaves out.
- A failed tokenize, detokenize, delete, or key or tweak call looked like
  it worked: the tools returned the API's error inside a successful result.
- `critical_delete_tokens` reported success when some tokens weren't
  deleted. It now fails and names their keys.
- `deactivate_key` and `deactivate_tweak` reported success for a version
  that doesn't exist or is already deactivated, since the API answers 204
  to both. They now check the version first and refuse.
- A random `vault_tokenize` or `critical_tokenize` was retried on a 429 or
  5xx, which could mint a second set of tokens and orphan the first. It is
  now sent once.
- `rotate_key` retried a cooldown 429 and then reported "Retry exhausted",
  losing the API's "Please wait ..." message. It now fails at once with
  that message, and isn't retried after a 5xx either, since a repeat of a
  rotation that went through runs into the cooldown.
- Key, tweak and namespace names are URL-encoded, so a `/`, `?`, `#` or
  `%` in a name no longer sends the call to a different route.

## [0.12.0]

### Added
- `get_policy` returns one policy with its status: PENDING while ALTR
  applies a change, then SUCCESS, FAILED or DISABLED.
- `set_policy_active` turns a policy off or back on without deleting it,
  as the console's Policy State switch does.
- `delete_policy` takes `force`, for a FAILED Databricks pushdown policy
  or FAILED row policy that ALTR can't remove from the database, as in
  the console.
- `disconnect_tag` takes `ignore_errors`, as `disconnect_tag_by_details`
  already did.
- `get_tags` takes `platform` and `tag_name`; `get_policies` takes
  `sort_by` and `order_by`.
- Rules can cover every value of a tag with `all_values: true`.

### Changed
- **Breaking:** Databricks masking uses connected governed tags, as the
  API now requires: it refuses `database_ids` on a new policy, since
  Databricks column-mask policies are retired. `connect_tag` connects a
  Databricks governed tag, and every tag tool works with it except
  `update_tag` and `get_tag_values`. Migration: connect the Databricks tag
  with `connect_tag(data_source, tag_name)`, then call `create_policy`
  without `database_ids` or `policy_type`.
- **Breaking:** `create_policy` creates the policy and up to 99 rules in
  one call, as the console does, and takes the policy type from how the tag
  is connected: tag policy for a Snowflake `governed` tag, pushdown policy
  for Snowflake native masking and for a Databricks governed tag. It
  refuses a tag that isn't connected; a tag still connecting, or one that
  failed to connect, gets a policy as in the console, with a `warning` in
  the result. `policy_type` and `database_ids` are gone; `rules`,
  `active` and `platform` are new. Migration: drop
  `policy_type` and `database_ids`, connect the tag first, and pass the
  rules to `create_policy` instead of a following `add_rules`.
- **Breaking:** `connect_tag` takes `data_source` instead of
  `database_name`, and finds that data source by its exact friendly name.
  It also takes `tag_database`, `protection_type`,
  `custom_role_provider_enabled` and `encryption_fpe_options` (with an
  optional `fpe_runtime`, "udf" or "container"), as the console's form
  does. Its result no longer carries a `job_id` or status, which the API
  never returned; `get_tags` shows the connection's status. Migration:
  rename `database_name` to `data_source`.
- **Breaking:** `update_tag` refuses an unknown `protection_type`,
  requires `encryption_fpe_options` (`key_name`, `tweak_name`,
  `alphabet`) for an FPE type and refuses it for any other, and refuses
  option keys it doesn't know. It takes `fpe_runtime` too.
  `protection_type` is required: before, leaving it out turned the tag
  into a governed tag. Migration: pass the tag's protection type, and its
  FPE options for an FPE tag, on every update.
- **Breaking:** `add_rules` applies at most 99 rules per call, in one
  batch. Before, it split a longer list into batches, and every batch
  after the first failed because the policy was still applying the one
  before. It also refuses a rule for a role and tag value the policy
  already has, which the API would replace whole, and a call while the
  policy is pending; `delete_rule` refuses that too, and deletes through
  the same batch call as the console. Migration: send more than 99 rules
  in several calls, waiting for `get_policy` to show SUCCESS in between;
  use `update_rule` to change an existing rule.
- **Breaking:** `update_rule` no longer takes `role` or `tag_value`. The
  API ignored them, so the call reported success without making that
  change. It now sends the whole rule with the change, as the console
  does, and keeps the settings left out at their latest values, including
  a change still being applied. Migration: to move a rule to another role
  or value, delete it and add a new one.
- **Breaking:** rule thresholds are checked as the API checks them:
  `access_rate_unit` and `day` lowercase, `action` `ALERT` or `BLOCK`, a
  known IANA timezone, hours 0-23 and minutes 0-59. The API refused other
  values. Thresholds on a pushdown policy are refused, as the API refuses
  them. Migration: lowercase `HOUR`, `MONDAY` and the like.
- **Breaking:** `get_policies`, `get_rules`, `get_tags` and
  `get_tag_values` raise an error when a page fails, instead of returning
  an empty or partial list. `get_tag_details`,
  `get_tag_details_by_group_id` and the policy and tag writes
  (`create_policy`, `add_rules`, `update_rule`, `delete_rule`,
  `delete_policy`, `connect_tag`, `update_tag`, `disconnect_tag`,
  `disconnect_tag_by_details`) raise the API's error too.
  Migration: handle the tool error (MCP `isError`) instead of checking
  `data.success`; a failed listing no longer reads as an empty list.
- `create_policy`, `add_rules` and `update_rule` check masking levels on
  pushdown policies too, against the platform the tag is connected on.
- Tool descriptions, the server instructions and the tag and policy docs
  describe connected Databricks governed tags and the console's flow.

### Fixed
- `get_policies` without a `policy_type` left out row access policies:
  it asked for type `ROW`, which the API calls `DB`, and read the refusal
  as an empty list. It now makes one listing of every type.
- `get_rules` dropped rules when the API split a group of rules across
  two pages.
- `get_tags` and `get_tag_values` asked for the first page again and again
  when there was more than one page.
- `get_tag_details`, `get_tag_details_by_group_id`, `update_tag` and
  `disconnect_tag` sent a tag, database or schema name containing `/`,
  `#`, `?` or `%` to the wrong URL. Each path segment is now encoded.

## [0.11.0]

### Changed
- **Breaking:** `create_sc_agent_task` and `update_sc_agent_task` build a
  classifier task's configuration as the console does: classification type 5,
  row sampling and every condition type. On create, the default sample is
  1000 rows (or 5 percent) on database repos, and S3 and FILESYSTEM repos get
  hashed metadata. Any configuration update to an existing classifier task
  also resets its sample strategy to ROWS and its condition types to the full
  list, and a new `sample_type` sent without `sample_size` gets its default
  size. A configuration that sets `classification_type`, `sample_strategy` or
  `condition_types` is refused. Migration: drop those three keys; use
  `sample_type` and `sample_size` to change the sample.
- **Breaking:** `update_sc_repo` takes only `redact_comments`, the one repo
  setting the console edits. Migration: replace
  `audit_properties={"redact_comments": "*"}` with `redact_comments=True`
  (`""` with `False`); recreate a repo to change its connection properties;
  `description` can no longer be changed.
- **Breaking:** `create_sc_agent` and `create_sc_sidecar` refuse a call
  without a public key, which the API needs. Migration: pass `public_key_1`.
- **Breaking:** an agent task's schedule `value` must be a 5-field cron
  expression, and its type `CRON`. A schedule update that leaves `value` out
  keeps the stored one as it is. Migration: convert 6-field or Quartz
  expressions (drop the seconds field and `?`); `type` can be omitted.
- `deregister_sc_sidecar_listener` is marked destructive, like the other
  sidecar deletes.
- The sidecar config docs give the limits and rules the API enforces:
  name and description lengths, repo usernames, absolute audit file paths,
  required Snowflake and Databricks audit fields, scope paths,
  `metadata_map` formats, and what each delete needs first. They list
  Cassandra's `local_datacenter` connection property, and say that a page
  can be empty and still carry a `contiguous_id`.
- **Breaking:** the audit report definition tools follow the console's
  report builder. `create_report_definition` requires `schedule_cron`,
  `required_approvals` (0-5) and `recipients` (1-20 email addresses), takes
  `lookback_days` of 1, 3, 7, 14, 30, 60 or 90, and keeps each report 90 days.
  The schedule uses the report window's `timezone`. Reports are scoped with
  `repo_names` (OLTP, with the repositories' types set by the tool) or
  `database_ids` (Snowflake, with a `warning` when there are none). Filters
  are one list of `{field, operator, values}` rows, with the console's fields
  and its `is`, `is_not`, `contains` and `does_not_contain` operators.
  Migration: replace `delivery` with `recipients`, scope with `repo_names` or
  `database_ids` instead of `repo_name`, `repo_type` or `database_id`
  filters, rewrite `filters` as operator rows, and drop `retention_days` and
  `schedule_timezone`. Several ORed filter groups, `starts_with` and
  `ends_with`, `policy_blocked` and `row_count` filters are no longer offered.
- **Breaking:** `update_report_definition` changes only the settings passed
  and keeps the rest, as the console's edit form does, instead of replacing
  the whole definition. Like a console edit, it also sets the schedule's
  timezone to the report window's and saves delivery as one enabled email
  channel, so after its next update a definition saved with a separate
  schedule timezone runs at a new time, one with email delivery turned off
  sends email again, and any other delivery channel is removed.
  `integration_type`, `retention_days` and `schedule_timezone` are no longer
  arguments. Migration: pass only the settings to change, and check the
  schedule time of definitions whose schedule timezone differs from their
  window's.
- **Breaking:** `create_report_sign_off` always approves with attestation,
  as the console's Approve does; `attestation`, `action` and `comments` are
  removed. Migration: drop them, and call the tool only when the user
  approves the report.
- **Breaking:** comments, pins and sign-offs are refused on an instance that
  needs no approvals, is finalizing or finalized, or is fully approved, and
  `update_report_definition` and `trigger_report_definition` are refused
  while one of the definition's reports is generating, as in the console.
- **Breaking:** the audit report list tools refuse a `limit` above 100, the
  API's page cap.
- The audit report docs describe the API's actual behavior: definitions are
  listed in no particular order, a trigger only starts a report, the
  5-minute trigger cooldown also follows scheduled runs, sign-offs through
  the server count as one user and add a comment, download links expire
  after 24 hours, and archived definitions return HTTP 409.

### Fixed
- `trigger_report_definition` returns the 5-minute cooldown's HTTP 429 at
  once, instead of retrying for about two minutes and then reporting only
  that the retries ran out.
- An audit report comment on an instance that doesn't exist is refused
  instead of being stored.
- `update_sc_agent_task` reset a task's timezone to UTC and dropped its
  `max_duration` when it changed the schedule, because the API replaces the
  schedule whole. It now keeps them unless the update replaces them.
- `list_sc_service_users` with `repo_name` could also list the service users
  of other repos whose names start with it. They are now left out.

## [0.10.0]

### Added
- `update_oltp_access_policy` changes a database repository policy's name or
  rules, as the console's editor does, keeping the rest. Migration: add it to
  `RESTRICTED_TOOLS` wherever `create_oltp_access_policy` is restricted.

### Changed
- **Breaking:** the access management tools build policies the way the
  console's Access Management Policy editor does, so every policy they create
  stays editable there.
  - `create_snowflake_access_policy` takes `roles`, `access`
    (`read`, `write` or `read_write`) and one target, by name (`object_type`,
    `names`, `database`, `schema`) or by tag (`tag_check_against`,
    `tag_database`, `tag_schema`, `tag_names`, `tag_values`), plus `refresh`
    (`none`, `daily`, `weekly` or `monthly`) with `refresh_time` in UTC,
    `refresh_day` and `refresh_week`. It no longer takes `rules`,
    `description`, `policy_maintenance` or `access_request_id`.
  - `update_snowflake_access_policy` takes the same arguments, all optional,
    and keeps whatever is left out. It no longer takes `rules` or
    `description`, and `policy_name` is optional; the description is kept.
  - `create_oltp_access_policy` takes rules with `access`, `users` or
    `groups`, `object_type` and one key per level, and fills in the database
    type from the repository. It no longer takes `description`,
    `database_type`, `database_type_name` or `case_sensitivity`.

  Migration: pass the new arguments instead of rule objects; see
  docs/access-management.md.
- `trigger_access_policy_check` refuses anything but a Snowflake policy
  (`GRANT#`), which is all the API refreshes, and says the run is queued.
- **Breaking:** `get_access_requests` lists up to 100 OPEN requests, newest
  first, by default, as the console does; before, it said leaving `status` out
  listed every status, but the API returns only OPEN ones. `limit` is capped at
  100, and `status` and `sort` take only values the API accepts. Migration:
  pass `limit` to get fewer, and an exact `status` value.
- `get_access_requests` takes `exclusive_start_key` as the previous page's
  `last_evaluated_key`, as an object or a JSON string, and says to send it
  with the same `status` and `requester` and to stop only when
  `last_evaluated_key` is absent. Paging past the first page also needs
  unified-policy 4.31.1 or later; before that the API rejects every key.
- `approve_access_request` and `deny_access_request` take an optional
  `justification` (up to 1000 characters), as the console does.
- **Breaking:** when the API call fails, including when the API refuses a
  request that isn't OPEN, `approve_access_request` and `deny_access_request`
  fail with the API's error instead of returning it in `data`. Before
  unified-policy 4.31.1 the API answers a closed request with 404. Migration:
  handle a tool error rather than checking `data.success`.

### Removed
- **Breaking:** `create_access_request` and `cancel_access_request`. The
  console reviews requests but doesn't file or cancel them. Migration: remove
  them from `RESTRICTED_TOOLS`.

### Fixed
- `get_policies` and `get_rules` failed with `400` on any listing longer than
  one page: the paging key went back to the API as a Python dict's text
  instead of JSON. Every paging key is now sent as JSON. A page after the
  first that fails now fails the call, instead of returning the pages so far
  as the whole listing.
- `update_snowflake_access_policy` removed a policy's refresh schedule, because
  the API deletes a schedule an update leaves out. It now resends the current
  schedule unless `refresh` replaces it.

## [0.9.0]

### Added
- `search_audits` and `search_query_audits` take `filter_tree`, a filter in
  the same format as DAM alert rules, ANDed with their other filters, and
  `timezone` for its `time_of_day` leaves. `search_audits` also takes
  `repo_name`. `filter_tree` is redacted from the log, as on the DAM
  Alerting tools.
- File scanning: `scan_object` classifies up to 128 KiB of content against a
  collection, one classifier in a collection (optionally with an unsaved
  edit of its definition), or an unsaved classifier, and returns the scan
  summary. `list_scan_objects`, `get_scan_object`, `get_scan_object_map` and
  `get_scan_object_supported_types` read past scans, their token maps and
  the supported content types. `content` and `content_base64` are redacted
  from the log.
- `list_report_groups` and `list_report_group_runs` list classification
  reports grouped by collection, method and datasource, and a group's runs.
- `get_job_exclusions` shows which exclusion paths a job applied and which
  matched nothing.
- `add_classifier_to_collections` and `remove_classifier_from_collections`
  change one classifier's collections in a single call. Migration: add them
  to `RESTRICTED_TOOLS` wherever `add_classifiers_to_collection` or
  `remove_classifiers_from_collection` is restricted.
- `list_classifier_tags` lists the key:value tags in use across classifiers,
  and `create_classifier` and `update_classifier` accept `tags`.
- `create_snowflake_job` and `create_file_classification_job`, and scan
  scopes and exclusions on every job tool (see Changed).
- Filters and sort options the API accepts: `get_classifiers` takes
  `prefix`, `order_by`, `sort_order` and `exclude_collection`;
  `get_collections` takes `sort_order`; `get_collection_classifiers` takes
  `prefix` and `sort_order`; `get_active_jobs` takes `status`, `job_type`,
  `classification_type` and `order`; the findings tools take `confidence`
  and accept several `confirmed_status` values, and
  `get_job_findings_classifiers` also takes `classifier_name`.
- `import_altr_managed_classifiers`, `get_altr_managed_timestamp` and
  `list_altr_managed_classifiers` take an optional `collection` slug
  (`regex`, `gdlp`, `aws-comprehend`, `snowflake-native`, `stoplight`), and
  the first two also accept `all`. Without it they use the `regex`
  collection, as before.
- `get_sc_agent_task` reads one agent task with its configuration and
  schedule. Migration: add it to `RESTRICTED_TOOLS` wherever
  `list_sc_agent_tasks` is restricted.
- `create_report_definition` and `update_report_definition` take
  `required_approvals` and `retention_days`.
- `create_sc_repo` and `update_sc_repo` take `connection_properties` and
  `audit_properties`, so S3, FILESYSTEM, Databricks and MongoDB repos can
  be set up, and audited SQL comments redacted. `connection_properties` is
  redacted from the log as a precaution.
- Repo user and service user tools take the `environment_variable` and
  `secret_file` credential sources.
- `list_sc_repos` takes `name_starts_with`.

### Changed
- **Breaking (configuration):** `MCP_HOST` defaults to `127.0.0.1` instead
  of `0.0.0.0`, and listening on any other address needs `MCP_AUTH_TOKEN`
  (see Security). A server over `sse` or `streamable-http` that relied on
  the old default still starts, but only its own host or container can
  reach it. Migration: set `MCP_HOST=0.0.0.0` and `MCP_AUTH_TOKEN`.
- **Breaking:** starting a classification scan now works the way the
  console's Classify Data wizard does, and sends the same request for the
  same choices. Every scan runs a collection of classifiers; where it runs
  depends on the source:
  - Snowflake: `create_snowflake_job`, with `processing_location`
    `altr_hosted` (the default) or `in_warehouse`.
  - Databricks: `create_databricks_job`, always ALTR Hosted.
  - Database repositories: `create_oltp_job`, through an agent.
  - S3 and filesystem repositories: `create_file_classification_job`,
    through an agent, with its `paths`, `exclude_paths`, file options and
    `metadata_map`.

  Every tool requires `collection_name` and refuses a collection with no
  classifiers. Scans are review-gated by default (`requires_review` true),
  sample 1000 rows per column (5 percent with `PERCENT`), and evaluate every
  condition type the processing location supports. Scopes are named the way
  the console asks for them (`schema` and `table`, `catalog` on Databricks,
  `database` on repositories) and exclusions are paths relative to the
  scope. On MySQL, MongoDB and Cassandra a table scope repeats the database
  in `schema`, and a scoped Oracle scan connects by its service name.
  Migration: a scan now stops at `AWAITING_REVIEW` until its findings are
  decided and `confirm_job_report` runs; pass `requires_review=false` to get
  the report as soon as the scan finishes, as 0.8.0 did.
  `create_databricks_job` now needs a `collection_name`; if you ran it
  without one, import the ALTR-managed GDLP collection
  (`import_altr_managed_classifiers` with `collection="gdlp"`) and pass its
  name (see `get_collections`) to keep scanning with Google's infoTypes.
- `get_active_jobs` describes every active status, including
  `AWAITING_REVIEW`, rather than only running and paused jobs.
- The `classification_type` filter on `get_jobs` and `get_active_jobs`
  describes code 1 as an ALTR Hosted scan and 5 as an In-Warehouse or agent
  scan, and marks 2, 3, 4, 6 and 1 without a collection as legacy codes
  that the job tools never create.
- `create_sc_repo` no longer requires `hostname` and `port`: S3 and
  FILESYSTEM repos reject them. `update_sc_repo` no longer requires
  `description`.
- `register_sc_sidecar_listener` requires `advertised_version`, as the API
  does. Calls without it were already rejected by the API.
- The repo user and service user tools refuse a request with no credential
  source (where the API needs one) or a second source, and
  `update_sc_service_user` refuses an update with nothing to change, before
  sending, rather than passing on a request the API rejects.
- `create_report_definition` and `update_report_definition` require
  `timezone`. The API already rejected a definition without it. Their
  `schedule_enabled` description says a schedule sent without it is saved
  disabled.
- **Breaking:** `create_report_sign_off` requires `attestation`; it
  defaulted to `true`, so an agent could attest to a report without anyone
  choosing to. Migration: pass `attestation` explicitly.
- Agent task descriptions match the current API: `classification_type`
  takes only 5, `sample_strategy` only ROWS, METADATA or PERCENT, and
  `condition_types` is the current way to choose what a classifier task
  evaluates. They also cover Snowflake and Databricks SIS tasks, the
  classifier `scope`, `exclusions`, `file_options`, `metadata_map` and
  `requires_review` fields, and which fields each task type can update.
- `search_system_audits` lists all 25 audit categories the API accepts, and
  `search_query_audits` gives its `limit` maximum as 100000.
- The classification docs and the agent job tools say that agent scans run
  Google DLP and Amazon Comprehend conditions with the agent's own Google
  Cloud and AWS credentials, and fail if the agent isn't configured for
  them, while ALTR Hosted scans run both with ALTR's own services. They
  said Google DLP ran only on ALTR Hosted scans, and
  `create_file_classification_job` said file contents never leave the
  agent's network, which isn't so when those conditions are present.

### Removed
- **Breaking:** `create_job` and `create_gdlp_job`. Use `create_snowflake_job`:
  `processing_location="in_warehouse"` for what `create_job` ran, and
  `"altr_hosted"` with a collection for a Google DLP scan. Add the
  ALTR-managed GDLP collection (`import_altr_managed_classifiers` with
  `collection="gdlp"`) to scan with Google's infoTypes. Scans without a
  collection are no longer offered, as in the console. Migration: replace
  `create_job` and `create_gdlp_job` in `RESTRICTED_TOOLS` with
  `create_snowflake_job`.
- **Breaking:** S3 and filesystem repositories on `create_oltp_job`. Use
  `create_file_classification_job`. Migration: add it to `RESTRICTED_TOOLS`
  wherever `create_oltp_job` is restricted.
- **Breaking:** the `condition_types`, `job_type`, `sample_strategy` and
  `classification_type` arguments of the job tools, and `task_id` on
  `create_oltp_job`. Every on-demand scan is a full scan, and on-demand
  metadata-only scans (`sample_strategy="METADATA"`) are no longer offered,
  as in the console; a scheduled classifier task (`create_sc_agent_task`)
  still accepts `sample_strategy` METADATA.
  GDLP BYOK (`classification_type` 6) is no longer offered; the console runs
  those scans as ALTR Native with the GDLP collection on an agent.
  Migration: stop passing these arguments. For a metadata-only scan of a
  database repository, use a scheduled classifier task; Snowflake and
  Databricks scans have no metadata-only option. For GDLP BYOK, run
  `create_oltp_job` with a collection that has Google DLP conditions.

### Fixed
- `update_report_definition` replaces the whole definition, but could not
  send `required_approvals` or `retention_days`, so every update reset
  them to 0 and 90. Both are now parameters, and the description lists
  every field an omitted argument clears or resets, including `filters`:
  an update without them reports on every event.
- Audit report filter match types are `starts_with` and `ends_with`; the
  descriptions said `prefix` and `suffix`, which the API rejects. The
  descriptions also list the current Snowflake filter fields and the
  boolean and range filter shapes.
- Postgres SIS tasks take `audit_file_type` `stderr`, not `log`.

### Security
- Bumped `joserfc` 1.7.5 -> 1.7.7 to clear CVE-2026-119284 (MEDIUM), where
  a very large compact JWS token used memory in proportion to its size
  before the size limit rejected it. It reaches us transitively through
  `fastmcp` and `authlib`, so only the lockfile changes. The server's own
  HTTP auth doesn't parse JWS tokens: it compares a shared token directly.
  `uvx altr-mcp` picks up the fix the next time your AI client starts it; a
  `pip` install needs `pip install -U joserfc`.
- The HTTP transports (`MCP_TRANSPORT=sse` or `streamable-http`) can now
  require a bearer token, and require one to accept connections from other
  machines. `MCP_HOST` defaults to `127.0.0.1` instead of `0.0.0.0`, and the
  server refuses to start with a non-loopback `MCP_HOST` unless
  `MCP_AUTH_TOKEN` (at least 32 characters) is set. A request without the
  token gets `401`. Without a token, a loopback server rejects a request
  whose `Host` or `Origin` is not a loopback name.
  `MCP_ALLOW_UNAUTHENTICATED=true` keeps the old behaviour, with neither
  check, for a server behind a gateway that authenticates every request.
  `stdio`, the default transport, is unchanged. Migration: if clients reach
  the server over the network, set `MCP_HOST=0.0.0.0` and `MCP_AUTH_TOKEN`,
  and send `Authorization: Bearer <token>` from each client. See "Running
  over HTTP" in the README.
- Bumped `authlib` 1.8.0 -> 1.9.1 to clear CVE-2026-96760 (CRITICAL),
  CVE-2026-114615 and CVE-2026-114616 (HIGH), and CVE-2026-114617 through
  CVE-2026-114620 (MEDIUM). It reaches us transitively through `fastmcp`,
  which doesn't cap the version, so only the lockfile changes. The server
  doesn't call `authlib` itself; `fastmcp` uses it only in its OAuth proxy,
  which this server doesn't enable. `uvx altr-mcp` resolves dependencies at
  each launch and picks up 1.9.1 the next time your AI client starts it. A
  `pip` install keeps 1.8.0 until you run `pip install -U authlib` in the
  same environment.

## [0.8.0]

### Added
- Review-gated classification jobs. `create_job`, `create_gdlp_job`,
  `create_databricks_job` and `create_oltp_job` accept `requires_review`,
  which holds the report until every finding is decided. Two new tools
  finish the review: `confirm_job_report` releases the report and
  `cancel_job_report` abandons it.
- `record_bulk_job_decision` approves or rejects every undecided finding
  matching a filter of classifiers, confidence tiers and a database path,
  with a `dry_run` option that returns the counts first.
  `revoke_bulk_job_decision` undoes one.
- `get_job_findings_leaves` lists every finding in a job in one paginated
  stream, optionally filtered by confidence tier.
- DAM Alerting tools (10): create, list, get, update and delete alert rules,
  and list, get, acknowledge and comment on the alerts they fire. Their
  `comment` and `filter_tree` arguments are redacted from the log. See
  `docs/dam-alerting.md`.
- `ALTR_DAM_ALERTING_BASE_URL` overrides the DAM Alerting endpoint, which
  defaults to `https://<ORG_ID>.dam-alerting.live.altr.com/v1/dam-alerting`.
- `get_supported_masking_types` lists the masking levels a policy type
  accepts.

### Changed
- Classifiers are defined through `compound_ruleset` only, and
  `create_classifier` now requires it. A regex classifier is a ruleset with
  a single ROW_DATA condition carrying the pattern and its
  `minimum_threshold`; sampling is configured on the job.
- `update_classifier` with a `compound_ruleset` also removes any legacy
  top-level pattern, so the ruleset alone decides matches. Include a
  ROW_DATA condition to keep a legacy regex. Classifiers not updated keep
  their existing definition.

### Removed
- The `pattern`, `minimum_threshold` and `sample_size` parameters of
  `create_classifier` and `update_classifier`.

  To migrate, move a regex into a `compound_ruleset` with one ROW_DATA
  condition, and pass `sample_size` (and `sample_type`) to the job tool
  instead:

  ```json
  {"operator": "AND", "conditions": [
    {"target": "ROW_DATA", "comparator": "matches",
     "pattern": "\\d{3}-\\d{2}-\\d{4}", "minimum_threshold": 80}]}
  ```

### Fixed
- The classification job tools describe only the option values the API
  accepts: `job_type` is `FULL` or `INCREMENTAL`, `create_oltp_job`'s
  `sample_strategy` is `ROWS`, `METADATA` or `COMBINED`, and `sample_type`
  is `ROWS` or `PERCENT`. `ENTROPY` is listed as a condition type and a
  classifier condition target.
- The job tools describe `condition_types` as the full set of targets to
  evaluate, which replaces the server default rather than adding to it.
- `create_oltp_job` with `sample_strategy` `METADATA` no longer sends
  sampling fields, which the API rejects for a metadata scan, and with
  `sample_type` `PERCENT` it asks for `sample_size` instead of sending the
  row-count default.
- `add_rules` and `update_rule` refuse a masking level that a tag policy
  cannot apply: a `TAG#` policy accepts 10000–10004. `update_rule` also
  refuses levels outside 10000–10009. The server instructions and the tool
  descriptions no longer present every level as valid on every policy; they
  give the levels each policy type accepts and say that the most permissive
  matching mask applies.

## [0.7.1]

### Security
- Under fastmcp 3.3 and later, a rejected tool argument's value could reach
  the log, and under fastmcp 3.4.3 and later also the error returned to the
  caller. Those versions report validation failures in forms the 0.7.0 fix did
  not cover. A fresh install of 0.7.0 resolves to an affected fastmcp version.

- Debug output from dependencies no longer reaches the log. Below `INFO`, only
  this server's own lines are written, whatever `LOG_LEVEL` or
  `FASTMCP_LOG_LEVEL` asks for. Libraries such as fastmcp, the MCP SDK and
  sse-starlette print raw requests and responses at `DEBUG`, which redaction
  cannot reach.

- Logs written by 0.7.0 under fastmcp 3.3 or later, or by any version with
  debug logging enabled, may hold argument values that failed validation, or
  whole requests and, under the `sse` and `streamable-http` transports, whole
  responses. That includes plaintext sent to the tokenize tools and returned by
  the detokenize tools. Review who can read them and how long they are kept.

## [0.7.0]

### Added
- `docs/logging.md` — what is logged, what is redacted, and where each guard
  sits.

### Changed
- All log output now goes through one pipeline. This package uses structlog
  and its dependencies use the standard library, and the two were rendered
  independently — so a single `LOG_FORMAT=json` run emitted three different
  formats on one stream, and only this package's own lines were actually JSON.
  structlog now hands its records to a stdlib formatter instead of writing
  them itself, so one handler renders both.

  Operator-visible consequences, all improvements but all changes:
  - Dependency log lines (httpx, fastmcp, uvicorn) now honor `LOG_FORMAT`.
    Under `json` they are JSON objects with `event`, `level` and `timestamp`,
    where before they were plain text, and in one case ANSI-coloured.
  - Those lines also carry the `correlation_id` bound for the tool call they
    occurred inside, so a retry or a transport warning can be tied to the
    call that caused it.
  - `fastmcp` installs handlers on its own logger and stops propagation;
    those are reclaimed at startup, because an application owns its logging
    policy. uvicorn does the same thing later, when an HTTP transport
    starts, so it is now told not to configure logging at all.
  - httpx's per-request line is held at `WARNING` and so no longer appears
    at `INFO` (see the security note below). It carried the upstream host,
    path and status, which no tool event reports, so an `upstream_request`
    line replaces it — the same facts, built from the base URL, with the
    query string never interpolated in.
  - Every line now names the logger it came from. One handler renders four
    sources, and the format string this replaced carried `%(name)s`.
  - Under `LOG_FORMAT=json` the fastmcp startup banner is suppressed. It is
    rich-rendered ASCII art, and the one thing on the stream a JSON parser
    cannot read.

  Anything parsing this server's stderr should be re-checked against the new
  output. The change is what makes the redaction below installable in one
  place instead of several.

### Security
- Tool arguments carrying credentials or user-supplied free text are no longer
  written to the log. Every tool call is logged at `INFO` with its arguments,
  and some tools take a secret or a plaintext value *as* an argument, so an
  unredacted argument line could carry it.

  Redacted: `values`, `text`, `comments`, `attestation`, `justification`,
  `statement_text_contains`, `filters`, `connection_string`, the bare
  credential names (`password`, `secret`, `credentials`, `passphrase`,
  `private_key`, `api_key`, `auth_token`, `access_key`), and any argument
  ending `_password`, `_secret`, `_credential`, `_credentials`,
  `_private_key` or `_passphrase`. Redaction is keyed on the argument name
  rather than the tool name, so a new tool taking one of these is covered when
  it is written; the suffix rule covers credential-bearing names nobody
  enumerated; and it recurses, since several tools take caller-shaped nested
  payloads where a matching name one level down is the same credential.

  Dictionary keys survive, so which fields were sent stays visible while their
  values do not. An omitted argument still logs as `None` rather than
  `<redacted>`, so "the caller left it out" remains distinguishable. Tokens are
  deliberately not redacted: a token exists to be handled freely, ALTR's Shield
  audit log is itself keyed by token, and `page_token`/`next_page_token` are
  cursors.

- Tracebacks no longer serialize frame locals. Locals hold tool arguments, so
  serializing them bypassed the redaction applied to the argument line. Under
  `json` the traceback transformer sets `show_locals=False` explicitly rather
  than relying on a library default that has changed before; under `console`
  the traceback is rendered by `format_exc_info`, which never emits locals.
  The safe renderer is installed at import time as well, and writes to stderr
  rather than stdout, so a consumer importing the decorator without
  configuring logging neither leaks nor corrupts the stdio transport.

- Tool arguments sent in a request's query string are no longer written to the
  log. httpx logs each request URL at `INFO`, and argument-name redaction
  cannot reach a URL a dependency builds. Per-request httpx logging is held
  at `WARNING`, which also covers query parameters added later.

- Validation failures no longer repeat the value they rejected, on either the
  caller-facing error or the log. Argument coercion happens above this
  package's own decorator, so it needs handling at two layers: a new
  `ValidationRedactionMiddleware` builds the returned error from the field path
  and message only, and a processor in the render chain strips rejected values
  out of anything about to be written — including a traceback rendered from a
  dependency's exception, which is where the value actually travels.

- **Operators upgrading from 0.6.0 or earlier should rotate any credential
  passed through a tool argument — it may be in their logs.** In practice
  `database_password` (`create_database`, `create_databricks_database`,
  `update_database`) and `connection_string` (`update_database`). Logs from
  those versions may also hold plaintext passed to the tokenize tools and
  free-text arguments, so review who can read them and how long they are kept.

  Tool results were already safe: only a count is logged, never the payload.

- Bumped transitive dependencies flagged by the Trivy vulnerability scan:
  `anyio` 4.13.0 → 4.15.1 (CVE-2026-63374, CVE-2026-64847) and `pyjwt`
  2.13.0 → 2.15.1 (one critical and five high advisories, among others).
  The previous `pyjwt` bump to 2.13.0 is no longer sufficient.

## [0.6.0]

### Added
- `REQUEST_TIMEOUT` sets the per-request timeout in seconds (default `30`),
  which was previously hardcoded. `MAX_RETRY_AFTER` bounds a server-sent
  `Retry-After` (default `60`). Both are documented in the README, and
  `docs/error-handling.md` now describes the retry and timeout behavior
  instead of stating that `Retry-After` is honored verbatim.

### Changed
- **Breaking (configuration):** `MAX_RETRIES` must now be `>= 1` and
  `MAX_RETRY_AFTER` must be `> 0`; the server refuses to start otherwise, so a
  deployment that sets either to `0` will fail to boot after upgrading.
  `stop_after_attempt(0)` previously made one attempt anyway, so `MAX_RETRIES=0`
  silently behaved like `1`. Migration: set `MAX_RETRIES=1` for "try once, never
  retry", or `DISABLE_RETRY=true` to skip the retry path entirely. Neither
  setting accepts `inf` or `nan` any longer — pydantic treats both as valid
  floats, and an infinite ceiling silently removes the bound it exists to
  impose.
- API calls share one `httpx.AsyncClient` per event loop instead of building
  one per request, so connections and TLS sessions are reused rather than
  discarded on every call and every retry. `get_job_report`'s presigned
  download shares it too, which also moves it off httpx's 5s default timeout.
  Two consequences worth knowing: the pool is now process-wide (100
  connections), so a saturating burst can surface as `PoolTimeout` on an
  unrelated call, and the shared client rejects all cookies — without that, a
  `Set-Cookie` from any one call (ALB stickiness, a WAF challenge) would replay
  on every later call to that host, which a per-request client could never do.

### Fixed
- Retry backoff no longer blocks the event loop. `_async_sleep` was declared
  `async` but delegated to `tenacity.nap.sleep`, which is `time.sleep`, so a
  single call waiting out a 429 stalled every other in-flight tool call for
  the length of its backoff — measured at zero progress on a concurrent task
  during a one-second wait. It now awaits `asyncio.sleep`. The test seam moved
  with it: the retry tests patched `tenacity.nap.sleep`, and because that hook
  is synchronous, a blocking implementation satisfied them. They now patch
  `api._async_sleep`, and two tests cover it — one driving the coroutine by
  hand to prove it suspends, one asserting other tasks progress during a
  backoff.
- A server-sent `Retry-After` is clamped to `MAX_RETRY_AFTER`. It was honored
  verbatim, and since every attempt counts against `MAX_RETRIES`, a
  `Retry-After: 86400` would have parked the call for a day with nothing to cut
  it short. Non-finite values are rejected rather than clamped: `nan` parses as
  a float, survives a `< 0` test, and survives `min()` too — every comparison
  against NaN is false, so `min(nan, 60.0)` is `nan` — and `asyncio.sleep(nan)`
  never wakes, which would have made the clamp meant to bound the wait the
  cause of an unbounded one.
- The locally computed backoff is bounded by the same ceiling.
  `wait_exponential_jitter`'s own default max is ~4.6e18 seconds, so raising
  `MAX_RETRIES` reintroduced an effectively unbounded wait on the path the
  client controls — at `MAX_RETRIES=10` the last wait actually taken is
  attempt 9's, around 256 seconds.
- `get_client()` is guarded by a lock and keyed by event loop rather than held
  in a single slot. Unsynchronized, a thread switch mid-update could hand back
  a client bound to another live loop, which raises `RuntimeError: ... bound to
  a different event loop` from inside httpx; a single slot also meant two live
  loops evicted each other's client on every lookup, losing the reuse the cache
  exists for. Every tool is `async` today so nothing runs on a worker thread,
  making this latent rather than live.
- `get_job_report` no longer discards the cause of either failure it can
  meet. An expired presigned URL reports its HTTP status: S3 answers one with
  a 403 and an XML body, so the unguarded `resp.json()` surfaced a
  `JSONDecodeError`. A failed report *creation* never got that far — the
  response carries no `url`, so `job_url["url"]` raised `KeyError: 'url'` and
  threw away the real 404. Both now return the documented
  `{success, status_code, message}` shape.
- Exceptions that stringify to nothing no longer produce a dangling message
  like `"PoolTimeout: "`, and the failing URL is logged alongside.

## [0.5.7]

### Added
- CI now runs the test suite on every Python version `requires-python`
  permits — 3.11, 3.12, 3.13 and 3.14 — and the classifiers list all four.
  Previously CI tested only 3.11, the classifiers stopped at 3.12, and 3.13
  and 3.14 were permitted by the metadata, advertised nowhere and never run.
  A test keeps the matrix, the classifiers and `requires-python` in step.

### Security
- Bumped `cryptography` 49.0.0 -> 50.0.0 to clear CVE-2026-69247 (HIGH). It
  reaches us transitively through `authlib`, `joserfc` and `secretstorage`,
  none of which cap the version, so a lockfile bump was enough -- no
  direct dependency was added.

### Changed
- `LICENSE.md` now carries a copyright notice for ALTR Solutions, Inc. and an
  `SPDX-License-Identifier`. It was the bare 595-line GPLv3 text with no
  copyright line and no version election, so nothing in the repository recorded
  which GPL grant applied — `pyproject.toml` said `GPL-3.0-or-later` and GitHub,
  reading only the license file, detected the ambiguous `GPL-3.0`.
  `GPL-3.0-only` and `GPL-3.0-or-later` are different grants and the license
  text is identical either way, so a notice is the only place the choice can
  live. A test now keeps the notice, `pyproject.toml` and the README in
  agreement.

- The server instructions sent to the model no longer enumerate individual
  tools. They said "These tools cover four areas" and then listed ten groups
  across 61 lines, naming 98 tools — 58 of the 156 registered ones appeared
  nowhere, and four whole domains were missing: Audit Reports, Vault
  Tokenization, Critical Tokenization, and Key Management. A domain absent
  from that text is one the model is less likely to reach for.

  In place of the list: a verb table (`get_`/`list_`, `create_`/`add_`,
  `disconnect_` versus `delete_`, `trigger_`, `search_`) so an unfamiliar
  tool's behavior is predictable, the `sc_` convention for sidecar
  configuration, and all 13 domains with one line each. The tool list the
  client already receives carries every name and description and is
  authoritative, so re-listing them added tokens and a list that was
  guaranteed to fall behind.

- `publish-mcp` no longer rewrites `server.json` from the tag before
  publishing. The committed file is what reaches the MCP Registry, and the job
  now checks it records the version being released instead of overwriting it.

  Stamping is what let that file rot for several releases: a wrong value had
  no consequence, so nothing ever surfaced it. It is safe to stop because the
  agreement is established before `publish-mcp` runs — the `test` job asserts
  `server.json` matches the newest `CHANGELOG.md` section, `verify-release`
  asserts the tag matches that same section, and `publish` needs both. That
  chain is now asserted by a test of its own, since dropping a link would
  silently remove the guarantee.

### Fixed
- `README.md` documented 9 of the 20 available settings. `MAX_RETRIES`,
  `DISABLE_RETRY` and all seven per-service endpoint overrides were
  undiscoverable without reading `settings.py`. The endpoint defaults derive
  from `ORG_ID` rather than from `ALTR_API_BASE_URL`, and four carry a
  version path segment; both are now documented accurately.
- Six `README.md` links pointed at `docs.dev.altr.com`, ALTR's dev
  documentation environment, from a file rendered on the PyPI project page.
  One link began `hhttps://` and could not be followed at all.

- The release gate treated any `## [...]` heading as a release, so a
  `## [Unreleased]` section at the top of `CHANGELOG.md` would have failed
  every release — with an error suggesting the tag be `Unreleased`. That
  heading is the standard Keep a Changelog convention, which this file's own
  header says the project follows, so it was a trap waiting for whoever
  adopted it. Only `MAJOR.MINOR.PATCH` headings count as releases now, and a
  changelog with no release section names the rename in the error rather than
  reporting the section merely absent.

  This also makes the two readers of this file agree. The `server.json` guard
  already matched semver headings only; the release gate did not, so they
  would have disagreed about which section was newest.

## [0.5.6]

### Security
- `mcp-publisher` is now pinned to a specific release (`v1.8.0`) and verified
  against a committed SHA-256 digest before it runs. It was fetched from
  `releases/latest` with no version pin, no checksum, and no `curl --fail`,
  then piped straight into `tar` and executed — in the job that holds
  `id-token: write` for the `io.github.altrsoftware` registry namespace. Any
  upstream release, or a replaced asset on an existing one, silently changed
  what we ran with permission to publish as us. Without `--fail`, an error
  page would also have been fed to `tar` as if it were the binary.

  The digest is committed here rather than taken from the release's
  `checksums.txt`, which would only have caught a corrupt download: anyone
  able to replace the tarball can replace the checksum file beside it.

### Fixed
- The `publish` and `publish-mcp` jobs ran with different permissions for no
  stated reason: both check out the repository, but only `publish-mcp`
  declared `contents: read`. A job-level permissions block replaces the
  workflow-level one outright, so this was a real difference rather than a
  cosmetic one. They now match.

## [0.5.5]

### Added
- Documentation is now checked against the live tool registry in CI. Tool names
  in `README.md`, `docs/`, `.env.example`, and `altr_mcp/instructions.md` must
  resolve to a registered tool, and every "N tools" claim must match what
  `register_all` actually registers. A new tool module fails the suite until it
  has a domain doc and a row in both documentation tables.
- `server.json` is now checked against the newest `CHANGELOG.md` section, so the
  version recorded there can no longer drift. It was stale going into this
  release, as it has been going into most of them.
- `verify-release` now requires the tag's `CHANGELOG.md` section to be the
  newest one, not merely present somewhere in the file. The old check would
  have passed a `v0.5.4` tag today, re-releasing an already-published version,
  because a non-empty `## [0.5.4]` section still exists further down. The
  check moved out of the workflow YAML into
  [`scripts/check_changelog.py`](scripts/check_changelog.py) so it can be unit
  tested — as inline shell it only ever ran during a live release, which is why
  the gap survived.

### Fixed
- The MCP handshake reported FastMCP's own version as `serverInfo.version`
  (3.2.4) rather than the package version (0.5.4). The server is now
  constructed with `version=`, so every client sees the real version. Anyone
  who read the server version from a client — to check an upgrade landed, or
  in a bug report — was reading the framework's version number.
- `altr-mcp --version` and `--help` were silently ignored: the flags were never
  parsed, so the server started on stdio instead. Interactively that looked
  like a hang, since the process sat waiting for MCP traffic on stdin. Both
  flags now work, and neither requires `ORG_ID`/`MAPI_*` to be set. An
  unrecognized flag is now an error rather than an unexpected server start.
- The PyPI package summary advertised "135 tools across 13 domains"; the server
  registers 156.
- The README domain table listed 9 of 13 domains and summed to 93 tools under a
  heading claiming 156. Access Requests, Audit Reports, Vault Tokenization,
  Critical Tokenization, and Key Management were missing entirely, and
  Classification was listed as 13 tools instead of 36.

## [0.5.4]

### Added
- Tag pushes now run a `verify-release` job that fails the release if the built
  version disagrees with the tag, or if `CHANGELOG.md` has no non-empty section
  for it. `publish` depends on it and `publish-mcp` depends on `publish`, so
  nothing downstream runs when it fails.
- A `RESTRICTED_TOOLS` entry matching no registered tool is now logged as a
  warning naming the entries, the first time a client lists tools, instead of
  being silently ignored.

### Fixed
- The `RESTRICTED_TOOLS` example in `.env.example` still listed
  `delete_database` and `delete_tag`, renamed to `disconnect_*` in 0.4.0. The
  middleware matches names exactly, so an operator who copied that example
  restricted two of the four tools they asked for and left the other two fully
  callable.

## [0.5.3]

### Fixed
- The package version is now derived from the git tag at build time
  (`uv-dynamic-versioning`) instead of being hardcoded in `pyproject.toml`.
  Tagging a release no longer requires a separate version bump commit, and the
  PyPI upload can no longer fail because `pyproject.toml` still carries the
  previously published version — which is what happened to `v0.5.2`. Builds
  outside a git checkout fall back to version `0.0.0+unknown`. The local version
  segment is deliberate: PyPI rejects any version carrying one, so a build
  environment that cannot read the tag fails the release rather than publishing
  a wrong version.

### Changed
- The release workflow now stamps the tag into `server.json` (`.version` and
  `.packages[].version`) before publishing to the MCP Registry, so the git tag
  is the single source of truth for the PyPI version and the registry entry
  alike. The values committed in `server.json` record the next intended
  release; they are not an input to the publish job.
- Documented the release procedure and its `git` prerequisite in
  [docs/releasing.md](docs/releasing.md).
- Removed broken documentation links from the README.

### Security
- Bumped the transitive `mcp` (MCP Python SDK) dependency 1.27.1 → 1.28.1 to
  resolve three HIGH severity CVEs flagged by the Trivy scan: CVE-2026-59950
  (WebSocket transport lacks Host/Origin validation), CVE-2026-52870
  (experimental task handlers allow cross-client task access/cancel), and
  CVE-2026-52869 (HTTP transports serve sessions without verifying the
  principal).

> `v0.5.2` was tagged but never published to PyPI or the MCP Registry — its
> changes ship in 0.5.3.

## [0.5.1]

### Added
- Published to the official MCP Registry (`io.github.altrsoftware/altr-mcp-server`).
  Added the `mcp-name` ownership token to the README so the registry can verify
  the PyPI package, and a `publish-mcp` GitHub Actions job that publishes to the
  registry via GitHub OIDC on each `v*` tag.

### Changed
- Migrated `server.json` to the current registry schema
  (`2025-12-11`): camelCase package fields, string `repository.id`, and a
  registry-compliant description (≤100 chars).

## [0.5.0]

### Fixed
- `create_gdlp_job` (Snowflake GDLP) posted to the removed `POST /v1/jobs/gdlp`
  endpoint, causing every call to fail with HTTP 500 after retry exhaustion. It
  now posts to `POST /v1/jobs/snowflake` with `classification_type: "gdlp"`, the
  current Classification API contract.
- `create_job` (ALTR-native Snowflake) posted to the deprecated generic
  `POST /v1/jobs` endpoint. It now posts to `POST /v1/jobs/snowflake` with
  `classification_type: "altr_native"`.

### Added
- `create_gdlp_job` now accepts optional `collection_name` (to scope which
  Google DLP infoTypes are inspected), `sample_size`, and `sample_type`.
- `create_databricks_job` now accepts optional `collection_name` to scope the
  GDLP infoTypes evaluated for a Databricks workspace scan.

### Security
- Bumped transitive/direct dependencies flagged by the Trivy vulnerability
  scan: `joserfc` 1.6.5 → 1.7.2 (CVE-2026-48990, JWS payload resource
  exhaustion) and `pydantic-settings` 2.14.1 → 2.14.2 (GHSA-4xgf-cpjx-pc3j,
  `NestedSecretsSettingsSource` symlink traversal outside `secrets_dir`).

## [0.4.0]

### Added
- `create_oltp_job` tool for running on-demand classification scans on OLTP
  databases (Oracle, MSSQL, MySQL, PostgreSQL) via a sidecar classification
  agent, wired to `POST /v1/jobs/oltp`. `create_job` remains Snowflake-only
  (it requires a numeric `database_id`, which OLTP sidecar repos do not have).
- `create_gdlp_job` tool for Snowflake GDLP (Google DLP) classification scans,
  wired to `POST /v1/jobs/gdlp`. A separate job type from ALTR-native
  `create_job` — it does not use a classifier collection.

### Changed
- Renamed 11 tools from `delete_*` to `disconnect_*` to distinguish removing an
  object from ALTR's view (the object still exists externally) from destroying
  the object itself:

  | Old name | New name |
  |----------|----------|
  | `delete_database` | `disconnect_database` |
  | `delete_tag` | `disconnect_tag` |
  | `delete_tag_by_details` | `disconnect_tag_by_details` |
  | `delete_sc_agent` | `disconnect_sc_agent` |
  | `delete_sc_repo` | `disconnect_sc_repo` |
  | `delete_sc_repo_user` | `disconnect_sc_repo_user` |
  | `delete_sc_service_user` | `disconnect_sc_service_user` |
  | `delete_sc_sidecar` | `disconnect_sc_sidecar` |
  | `delete_sc_sidecar_binding` | `disconnect_sc_sidecar_binding` |
  | `delete_agent_instance` | `disconnect_agent_instance` |
  | `delete_sidecar_instance` | `disconnect_sidecar_instance` |

  Truly destructive tools keep `delete_*` (`delete_policy`, `delete_rule`,
  `delete_classifier`, `delete_collection`, `delete_sc_agent_task`,
  `vault_delete_tokens`, `critical_delete_tokens`, `delete_task_telemetry`).
  Migration: update any `RESTRICTED_TOOLS` configuration or client code that
  references the old `delete_*` names.

### Security
- Bumped transitive dependencies flagged by the Trivy vulnerability scan:
  `starlette` 1.0.0 → 1.3.1 (CVE-2026-48710), `cryptography` 48.0.0 → 49.0.0
  (GHSA-537c-gmf6-5ccf), `pyjwt` 2.12.1 → 2.13.0 (CVE-2026-48526), and
  `python-multipart` 0.0.28 → 0.0.32 (CVE-2026-53539).
