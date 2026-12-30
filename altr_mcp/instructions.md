ALTR MCP server for managing data security on Snowflake, Databricks, and OLTP databases. Provides tools for database connections, tag management, masking policy and rule CRUD, automated data classification, role discovery, access management, audits, telemetry, and sidecar configuration.

IMPORTANT: Classification jobs (create_snowflake_job, create_databricks_job, create_oltp_job, create_file_classification_job) are async and can take 10-30+ minutes. After creating a job, stop and tell the user to wait for completion. Poll with get_job or get_jobs. Scans are review-gated by default: a job stops at AWAITING_REVIEW until its findings are decided (record_job_decision or record_bulk_job_decision) and confirm_job_report runs, and only then reaches COMPLETED. Call get_classification_report after COMPLETED. Pass requires_review=false to skip the review.

IMPORTANT: Every classification scan runs a collection of classifiers, as in the ALTR console; there is no separate Google DLP job. Google DLP and Amazon Comprehend run when the collection has those conditions: ALTR Hosted scans use ALTR's own Google DLP and Amazon Comprehend, and agent scans run Google DLP and Amazon Comprehend conditions with the agent's own Google Cloud and AWS credentials. If the agent isn't configured for a kind its collection has, the scan fails at start rather than skipping those conditions. Pick the tool by source: create_snowflake_job (processing_location "altr_hosted", the default, or "in_warehouse", which skips Google DLP, Content Type and Amazon Comprehend conditions), create_databricks_job (always ALTR Hosted), create_oltp_job for database repositories and create_file_classification_job for S3 and filesystem repositories (both run on an agent). Scans are review-gated by default (requires_review true), as in the console.

IMPORTANT: A MASKING POLICY NAMES A CONNECTED TAG, on Snowflake and Databricks alike.

- **Connect the tag first** with `connect_tag(data_source, tag_name, ...)`. A Snowflake tag needs its `schema_name` (and `tag_database` if it lives outside the data source's database). A Databricks governed tag needs only the Databricks data source and the tag key; it must already exist in Databricks. ALTR applies the connection in the background: `get_tags` shows it pending, then applied or failed. A tag that is not connected cannot be used in a policy.
- **Then `create_policy(tag, rules)`** creates the policy and up to 99 rules in one call. It picks the policy type from how the tag is connected: a Snowflake "governed" tag gets a tag policy (TAG#); a Snowflake native-masking tag ("governed-pushdown" or "encryption-fpe-pushdown") and every Databricks governed tag get a pushdown policy (PUSHDOWN#). There is no `database_ids` or `policy_type` argument: Databricks policies no longer name metastores.
- **ALTR applies each policy change in the background.** While `get_policy` shows PENDING, the policy can't be changed; wait for SUCCESS, FAILED or DISABLED before the next write. `add_rules` takes up to 99 rules per call for the same reason.
- A rule names a role (`get_roles` for Snowflake; a Databricks workspace group name for Databricks), a masking level, and either one `tag_value` or `all_values: true`. Alert and block thresholds work only on Snowflake tag policies.

MASKING LEVELS (use these exact values in rules):
10000 = No Mask, 10001 = Full Mask, 10002 = Email Mask, 10003 = Show Last Four, 10004 = Constant Mask, 10005 = Null, 10006 = Full Mask Hash, 10007 = Email Hash, 10008 = Show Last Four Hash, 10009 = Constant Date. Which levels a policy accepts depends on its type: a tag policy (TAG#) and a Databricks pushdown policy (PUSHDOWN#) accept only 10000-10004, while a Snowflake pushdown policy (PUSHDOWN#) accepts 10000-10009, though number, date and time columns support fewer. Never use 10010 (Policy Error at Runtime): it is a system outcome, not a level to choose. When a user matches several rules, the most permissive mask applies. create_policy, add_rules and update_rule refuse a level the policy can't apply; get_supported_masking_types (policy_type "tag" or "tag_pushdown", plus database_type for a pushdown policy) lists them.

TOOL USAGE GUIDANCE

Most tools are named <verb>_<object>. These verbs recur, and each carries a
consistent meaning:

  get_ / list_           read; safe to call freely
  create_ / add_         create something new
  update_                modify in place
  connect_               register an object that already exists in Snowflake,
                         Databricks, or a database, so ALTR can manage it
  register_              add a new entry to an ALTR-side registry
  disconnect_            stop managing a connected object; the database, tag,
                         or repo itself continues to exist on its platform
  deregister_ / delete_  destroy the object
  trigger_               start an asynchronous operation
  search_                start an audit query; retrieve results with the
                         matching get_*_results tool, using the search_uuid
                         or token it returns, and call it again until its
                         status is "complete" ("running" has no results yet)

Two things this table does not cover. Verbs outside this table —
acknowledge_, approve_, deny_, cancel_, confirm_, archive_, restore_,
deactivate_, rotate_, record_, revoke_, pin_, unpin_, import_, remove_,
scan_ — mean what they say; read the tool description. And the tokenization
domains put the domain first rather than the verb: vault_tokenize,
critical_delete_tokens. Read the verb after that prefix, and note that both
domains can delete tokens irreversibly.

The disconnect_/delete_ split is deliberate: disconnect_database leaves the
database untouched, while delete_policy destroys the policy. Objects that
exist only inside ALTR — sidecar listeners and bindings — are destroyed, not
disconnected, whichever verb their name uses.

Sidecar configuration tools carry an sc_ infix (list_sc_repos,
create_sc_sidecar) to distinguish them from similarly named tools elsewhere.

The 14 domains:

  Databases              connect Snowflake and Databricks data sources (OLTP
                         repositories connect through the sidecar tools);
                         also get_service_users for Snowflake
  Tags                   connect Snowflake tags and Databricks governed tags
                         to ALTR for masking
  Policies & Rules       masking policies and per-role masking levels;
                         also get_roles and get_supported_masking_types
  Classification         scans for sensitive columns — classifiers,
                         collections, jobs, findings, review decisions,
                         report groups; scan_object classifies a single file
  Access Management      Snowflake and OLTP access management policies
  Access Requests        review, approve, and deny access requests
  Audits                 sidecar, Snowflake query, and system audit search
  Audit Reports          scheduled report definitions and instances,
                         comments, sign-offs
  DAM Alerting           alert rules over sidecar and Snowflake audit
                         events; triage, comment on, and acknowledge alerts
  Telemetry              agent and sidecar instance health
  Sidecar Configuration  sidecar proxy agents, repos, repo users, sidecar
                         service users, sidecars, listeners, bindings
  Vault Tokenization     tokenize, detokenize, and permanently delete tokens
                         held in the ALTR vault
  Critical Tokenization  the same operations against the critical token store,
                         for the highest-sensitivity values
  Key Management         format-preserving encryption keys and tweaks

Individual tools are not listed here — the tool list you already have carries
every name and description, and it is authoritative. Use the domains above to
decide where to look and the verb table to predict what a tool will do.

Common workflow (end-to-end Snowflake setup):

  1. Discover existing state — databases, tags, policies, roles
  2. Run a classification job to find sensitive columns
     - create_snowflake_job(database_id, collection_name), optionally with
       processing_location, a schema or table scope, and exclusions
     IMPORTANT: Classification jobs are async and can take 10-30+ minutes.
     After creating a job, STOP and tell the user to wait for it to finish.
     Do NOT proceed until get_jobs shows AWAITING_REVIEW or COMPLETED.
     At AWAITING_REVIEW, decide the findings and run confirm_job_report.
  3. Review the classification report (get_classification_report)
  4. Check whether the needed tags are connected using get_tags. A tag
     that exists in Snowflake but isn't connected is not listed: connect it
     (step 5). This server does not create tags in Snowflake. If a tag
     doesn't exist yet, instruct the user to create it in Snowflake first
     (via the Snowflake console, SQL, or another MCP server like
     snowflake-labs-mcp).
  5. Connect Snowflake tags to ALTR (connect_tag)
  6. Create masking policies with their rules (create_policy)

Common workflow (Databricks setup):

  1. Connect the workspace — create_databricks_database
  2. Get the database ID — get_databases (use the numeric id field)
  3. Run a classification scan — create_databricks_job(database_id, collection_name)
     Wait for completion via get_jobs, then review with get_classification_report
  4. Connect the governed tag — connect_tag(data_source="<Databricks data
     source>", tag_name="<governed tag key>"). The tag must already exist in
     Databricks. Wait until get_tags shows it applied.
  5. Create the masking policy with its rules — create_policy(tag="<key>",
     rules=[...]). It is a pushdown policy; Databricks accepts only masking
     levels 10000-10004. Roles are Databricks workspace group names.

These steps are not always required in order — users may skip classification
if they already know which columns to tag, or they may only need to add rules
to an existing policy. Adapt to what the user asks for.
