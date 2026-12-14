# Tag Tools (8 tools)

Connect Snowflake tags and Databricks governed tags to ALTR, inspect them, and disconnect them. A masking policy names a connected tag; see [Policies & Rules](policies.md).

## Snowflake and Databricks

Both platforms' tags are connected objects in ALTR, with a `tag_group_id`, a status, and a place in `get_tags`. They differ in what you connect and how they mask:

| | Snowflake tag | Databricks governed tag |
|---|---|---|
| Connected with | `connect_tag(data_source, tag_name, schema_name, ...)` | `connect_tag(data_source, tag_name)` with the governed tag key |
| Protection types | `governed` (ALTR masking, default), `governed-pushdown` (native masking), `tokenized-vault`, `encryption-fpe`, `encryption-fpe-pushdown`, as your account's features allow | `governed-pushdown` only (native masking) |
| `database_type_enum` in `get_tags` | 9 | 24 |
| `database_name` / `schema_name` in `get_tags` | The tag's Snowflake database and schema | The metastore ID and the data source ID; pass them back as listed |
| Allowed values | `get_tag_values` | Not available through this server; use the values defined on the tag in Databricks |
| Changed with `update_tag` | Yes | No — the API refuses it; disconnect and connect again |
| Policy it gets | Tag policy, or pushdown for a pushdown protection type | Pushdown policy |

Connecting is asynchronous. `get_tags` shows a tag with `masking_pending` while ALTR applies it, then `masking_applied` or `masking_failed`. A failure carries `error` (`code`, `message`) and, on Databricks, `conflicts`: columns that already have a mask or policy of their own. The status object's `protection_type` is the type the tag was connected with.

This server connects existing tags; it does not create tags in Snowflake or Databricks.

## Tool Summary

| Tool | Description |
|------|-------------|
| `get_tags` | List connected tags, on either platform |
| `get_tag_values` | List a Snowflake tag's values |
| `get_tag_details_by_group_id` | Get a connected tag by group ID |
| `get_tag_details` | Get a connected tag by database, schema and name |
| `connect_tag` | Connect a Snowflake tag or a Databricks governed tag |
| `update_tag` | Replace a Snowflake tag's masking configuration |
| `disconnect_tag` | Disconnect a tag by group ID |
| `disconnect_tag_by_details` | Disconnect a tag by database, schema and name |

## Tool Details

### get_tags

List the connected tags, following every page (50 per page, by `contiguous_id`). A failed page raises an error.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `platform` | str | no | `snowflake` or `databricks`. Omit for both |
| `tag_name` | str | no | Exact tag name, to list every place it is connected |

---

### get_tag_values

List a Snowflake tag's values, for `tag_value` in rules. Pages by offset, 100 at a time. The match is a contains match on the tag name, so check each item. Snowflake only.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `tag_name` | str | yes | Tag name from `get_tags` |

---

### get_tag_details_by_group_id

Get a connected tag by its group ID, with its masking configuration and status. Works for both platforms.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `tag_group_id` | str | yes | Tag group identifier from `get_tags` |

---

### get_tag_details

Get a connected tag by its database, schema and name, as `get_tags` lists them. Works for both platforms.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `database_id` | int | yes | ALTR data source ID |
| `database_name` | str | yes | Database name as `get_tags` lists it (the metastore ID on Databricks) |
| `tag_name` | str | yes | Tag name |
| `schema_name` | str | yes | Schema name as `get_tags` lists it (the data source ID on Databricks) |
| `protection_type` | str | no | Filter: `governed`, `governed-pushdown`, `tokenized-vault`, `encryption-fpe` or `encryption-fpe-pushdown` |

---

### connect_tag

Connect a tag to ALTR so masking policies can use it, as the console's Connect Tag form does. The data source's type decides the platform.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `data_source` | str | yes | Friendly name of the Snowflake or Databricks data source (`friendlyDatabaseName` from `get_databases`) |
| `tag_name` | str | yes | Snowflake tag name, or Databricks governed tag key |
| `schema_name` | str | Snowflake | The tag's schema |
| `tag_database` | str | no | Snowflake: the database holding the tag, if not the data source's own |
| `protection_type` | str | no | Snowflake: `governed` (default), `governed-pushdown`, `tokenized-vault`, `encryption-fpe` or `encryption-fpe-pushdown` |
| `custom_role_provider_enabled` | bool | no | Snowflake: use the custom role provider UDF. Default `false` |
| `encryption_fpe_options` | dict | FPE types | `key_name`, `tweak_name`, `alphabet` (`numeric`, `alphabetic` or `alphanumeric`), optional `is_padded` and `fpe_runtime` |

On Databricks the tool sends only the data source and the tag key with `governed-pushdown`, and refuses the Snowflake-only arguments. The tag must already exist in Databricks: ALTR doesn't check, and the connection then fails. A data source that isn't connected yet, or whose connection hasn't been tested, is refused by the API.

For an FPE type, `fpe_runtime` works as in the console: `encryption-fpe` runs on the ALTR UDF (`udf`, the default) or in the encryption container (`container`); `encryption-fpe-pushdown` always runs in the container.

**Examples:**
```python
connect_tag(data_source="Sales", tag_name="PII", schema_name="GOVERNANCE")
connect_tag(data_source="Lakehouse", tag_name="pii_level")
```

---

### update_tag

Replace a connected Snowflake tag's masking configuration. The console has no edit; it disconnects and connects the tag again. The API refuses this for a Databricks tag. Every setting is replaced, so pass the tag's current values (from `get_tag_details_by_group_id`) for anything that should not change.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `tag_group_id` | str | yes | Tag group identifier from `get_tags` |
| `database_id` | int | yes | ALTR data source ID |
| `friendly_name` | str | yes | Display name for the tag in ALTR |
| `protection_type` | str | yes | `governed`, `governed-pushdown`, `tokenized-vault`, `encryption-fpe` or `encryption-fpe-pushdown` |
| `custom_role_provider_enabled` | bool | no | Enable custom role provider UDF. Default `false` |
| `mask_data_type_list` | str or list[str] | no | Data types to mask |
| `encryption_fpe_options` | dict | FPE types | As in `connect_tag` |

---

### disconnect_tag

Disconnect a tag, removing its masking. Works for both platforms. ALTR disconnects it in the background.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `tag_group_id` | str | yes | Tag group identifier from `get_tags` |
| `ignore_errors` | bool | no | Force the disconnect even if ALTR can't clean up the database, as in the console's "Trouble disconnecting?" step. It can leave masking objects behind; try without it first. Default `false` |

---

### disconnect_tag_by_details

Disconnect a tag by its database, schema and name, as the console does. Use the values `get_tags` lists.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `database_id` | int | yes | ALTR data source ID |
| `database_name` | str | yes | Database name as `get_tags` lists it (the metastore ID on Databricks) |
| `schema_name` | str | yes | Schema name as `get_tags` lists it (the data source ID on Databricks) |
| `tag_name` | str | yes | Tag name to disconnect |
| `ignore_errors` | bool | no | Force the disconnect, as in `disconnect_tag`. Default `false` |
