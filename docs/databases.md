# Database Tools (10 tools)

Manage database connections in ALTR. Connect Snowflake and Databricks data sources, update their settings, check their connection, and remove them.

## Tool Summary

| Tool | Description |
|------|-------------|
| `get_databases` | List all databases connected to ALTR |
| `get_database_id` | Get the numeric ALTR database ID for a database name |
| `get_service_users` | List service users available for connections |
| `get_database` | Get one data source's connection settings |
| `get_database_status` | Check a data source's connection and missing permissions |
| `create_database` | Connect a Snowflake database through a service user |
| `create_databricks_database` | Connect a Databricks workspace through a service principal |
| `update_database` | Change a data source's settings |
| `trigger_database_status_sync` | Check a data source's connection again |
| `disconnect_database` | Disconnect and remove a database from ALTR |

## Tool Details

### get_databases

List every data source connected to ALTR, with each one's ID (needed for classification jobs), name, type and connection metadata. The API returns at most 50 a page; the tool reads every page and returns `{databases, count}`.

**Parameters:** None

---

### get_database_id

Get the ALTR database ID for a database name. Required before creating classification jobs. Returns `{databases, count}` with the data sources named exactly `database_name`, or, if none, those whose name differs only in case. An empty list means no data source has that name.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `database_name` | str | yes | Friendly database name as shown in the ALTR UI |

---

### get_service_users

List service users available for database connections. Returns `{users}` with every Snowflake service user, across all pages, and the IDs `create_database` needs. Service users are Snowflake only; Databricks connects through a service principal.

**Parameters:** None

---

### get_database

Get one data source's connection settings, as the console's edit drawer shows them: its name, type, hostname, whether it is connected and connecting (`isConnected`, `inProgress`), `lastConnectedTime`, the service user, warehouse and role (Snowflake), the service principal and compute cluster (Databricks), and the FPE runtime location. Passwords and secrets are never returned.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `database_id` | int | yes | Numeric ALTR database ID (from `get_databases`) |

---

### get_database_status

Check a data source's connection, as the console's status column does. Returns `isConnected`, `inProgress` (ALTR is still connecting or applying a change), `lastConnectedTime`, `missingPermissions` (true when ALTR lacks a grant) and `missingPermissionsDescription`, which describes each missing grant. Call it after connecting or updating a data source, and after `trigger_database_status_sync`.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `database_id` | int | yes | Numeric ALTR database ID (from `get_databases`) |

---

### create_database

Connect a Snowflake database to ALTR through a service user, as the console does. The service user (from `get_service_users`) carries the account, hostname and key pair. For Databricks, use `create_databricks_database`. ALTR connects in the background: check with `get_database_status` until `inProgress` is false.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `friendly_database_name` | str | yes | Display name for the data source in ALTR |
| `database_name` | str | yes | Snowflake database name (e.g. `"MY_DATABASE"`) |
| `service_user_id` | str | yes | Service user ID from `get_service_users` |
| `max_number_of_connections` | int | no | Max concurrent connections (default 5) |
| `warehouse_name` | str | no | Snowflake warehouse to use. Defaults to the service user's |
| `snowflake_role` | str | no | Snowflake role to use. Defaults to the service user's |

---

### create_databricks_database

Connect a Databricks workspace to ALTR through a service principal, as the console does. ALTR signs in with the service principal's OAuth secret, which is stored encrypted and never returned. ALTR connects in the background: check with `get_database_status` until `inProgress` is false. The `database_id` returned is required for `create_databricks_job`.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `friendly_database_name` | str | yes | Display name for the data source in ALTR |
| `hostname` | str | yes | Workspace URL with https (e.g. `"https://adb-1234567890.azuredatabricks.net"`) |
| `databricks_service_principal_id` | str | yes | The service principal's application ID (a UUID) |
| `oauth_secret` | str | yes | An OAuth secret of that service principal |
| `databricks_cluster_id` | str | no | Compute cluster to run on, at most 128 characters. Omit to run on serverless compute |

---

### update_database

Change a data source's settings, as the console's edit drawer does. Only the settings you pass change; read the current ones with `get_database`.

- **Snowflake:** `friendly_database_name`, `max_number_of_connections`, `service_user_id`, `warehouse_name`, `snowflake_role` and the FPE runtime location. Changing the service user, warehouse or role makes ALTR reconnect; the others are kept from the stored values, and a new service user must have the same hostname. The FPE runtime location takes `fpe_runtime_database` and `fpe_runtime_schema` together; pass `""` for both to clear it. It can't change while FPE columns or tags use it.
- **Databricks:** `friendly_database_name`, `databricks_service_principal_id`, `oauth_secret` and `databricks_cluster_id`. A new service principal needs its `oauth_secret`; a new secret alone keeps the stored service principal. After a new secret or cluster, ALTR checks the connection again, as the console does; that check's response is returned as `status_sync`. The update is saved even if `status_sync` failed; an HTTP 400 there means a check was already running, so read `get_database_status` later.

`reinvoke=true` retries a Snowflake data source whose connection failed, as the console's Retry Connection button does; pass nothing else with it. Credential and cluster changes are refused while ALTR is still connecting (`inProgress`).

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `database_id` | int | yes | Numeric ALTR database ID (from `get_databases`) |
| `friendly_database_name` | str | no | New display name |
| `max_number_of_connections` | int | no | Max concurrent connections (Snowflake) |
| `service_user_id` | str | no | Service user ID from `get_service_users` (Snowflake) |
| `warehouse_name` | str | no | Snowflake warehouse |
| `snowflake_role` | str | no | Snowflake role |
| `fpe_runtime_database` | str | no | Database of the FPE runtime location (Snowflake) |
| `fpe_runtime_schema` | str | no | Schema of the FPE runtime location (Snowflake) |
| `databricks_service_principal_id` | str | no | Service principal application ID (Databricks) |
| `oauth_secret` | str | no | The service principal's OAuth secret (Databricks) |
| `databricks_cluster_id` | str | no | Compute cluster ID (Databricks); `""` runs on serverless compute |
| `reinvoke` | bool | no | Retry a failed Snowflake connection. Default: `false` |

---

### trigger_database_status_sync

Check a data source's connection again, as the console's Check Connection button does. Sets `inProgress` until the check finishes; read the result with `get_database_status`. Refused with HTTP 400 while a check or change is already in progress.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `database_id` | int | yes | Numeric ALTR database ID (from `get_databases`) |

---

### disconnect_database

Disconnect a data source from ALTR; the database itself is not affected. Refused while columns are protected, row policies, connected Snowflake tags or Databricks pushdown policies still use it, and while ALTR is connecting (`inProgress`). A Snowflake data source is removed in the background.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `database_id` | int | yes | Numeric ALTR database ID (from `get_databases`) |
| `ignore_errors` | bool | no | Snowflake only: force removal even if cleanup in Snowflake fails, as the console's Force Remove does. ALTR objects may then be left in Snowflake to review by hand. Default: `false` |
