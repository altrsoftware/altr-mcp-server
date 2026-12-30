import re

from fastmcp import FastMCP
from mcp.types import ToolAnnotations
from altr_mcp.utils.logging import log_tool
from altr_mcp.settings import get_settings
from altr_mcp.utils import audit
from altr_mcp.utils.filter_tree import parse_filter_tree, uses_dimension
from altr_mcp.utils.results import failure


# The API quotes a rejected regex or CIDR, and search terms stay out of the logs.
_QUOTED_TERM = re.compile(r"(invalid (?:regex|CIDR)) .*", re.DOTALL)


def _filter_body(filter_tree, timezone) -> dict | None:
    """The optional search body, or None to send no body at all."""
    if filter_tree is None:
        if timezone is not None:
            raise ValueError("timezone applies only with filter_tree.")
        return None
    tree = parse_filter_tree(filter_tree)
    # The API requires timezone for a time_of_day leaf and refuses it otherwise.
    if uses_dimension(tree, "time_of_day"):
        if not timezone:
            raise ValueError(
                "A filter_tree with a time_of_day leaf needs timezone.")
    elif timezone is not None:
        raise ValueError(
            "timezone is allowed only when filter_tree has a time_of_day leaf.")
    body = {"filter": tree}
    if timezone:
        body["timezone"] = timezone
    return body


def _filter_value(value):
    """A search filter trimmed as the console does, or None when blank.

    The API matches the whole value, so a padded one matches nothing.
    """
    if isinstance(value, list):
        return [v for v in map(_filter_value, value) if v is not None] or None
    if isinstance(value, str):
        return value.strip() or None
    return value


def _checked(response, action: str):
    """The response, or a raise with the API's reason when the call failed."""
    reason = failure(response, read_error=True)
    if reason is not None:
        reason = _QUOTED_TERM.sub(r"\1", reason)
        raise ValueError(f"{action} failed: {reason}")
    return response


def _started(response, action: str) -> dict:
    """The response to a search, or a raise when it has no search_uuid."""
    if not _checked(response, action).get("search_uuid"):
        raise ValueError(f"{action} failed: the API didn't return a search_uuid.")
    return response


def _results(response, action: str, rows: str, nested: bool = False) -> dict:
    """The response with a status, so a running search can't pass for an empty one.

    The API answers 202 with a null audit list while a search runs. rows is the
    list's key; nested means it sits inside the body's `data`.
    """
    body = dict(_checked(response, action))
    if body.pop("status_code", None) == 202:
        if not nested:
            body.pop(rows, None)
        return {"status": "running", **body}
    holder = body.get("data") if nested else body
    if not isinstance(holder, dict) or rows not in holder:
        # Such as a gateway's HTML page with a 200.
        raise ValueError(f"{action} failed: the API didn't return an audit list.")
    return {"status": "complete", **body}


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    @log_tool
    async def search_audits(
            limit: int | None = None,
            offset: int | None = None,
            from_date_time: str | None = None,
            to_date_time: str | None = None,
            consuming_user: str | list[str] | None = None,
            consuming_user_email: str | list[str] | None = None,
            query_id: str | list[str] | None = None,
            sidecar_id: str | list[str] | None = None,
            sidecar_instance_id: str | list[str] | None = None,
            table_name: str | list[str] | None = None,
            schema_name: str | list[str] | None = None,
            database_name: str | list[str] | None = None,
            column_name: str | list[str] | None = None,
            statement_type: str | list[str] | None = None,
            statement_text_contains: str | None = None,
            order_by: str | None = None,
            sort_by: str | None = None,
            repo_name: str | list[str] | None = None,
            filter_tree: str | dict | None = None,
            timezone: str | None = None
            ) -> dict:
        """Search sidecar query audits with filters.

        Triggers an async search and returns a search_uuid (valid 30 days).
        Use `get_audit_results` with the search_uuid to retrieve results.
        All filters are combined with AND logic. Spaces around a filter value
        are trimmed, and a blank value is ignored.

        Args:
            limit: Max results (default 10000, max 10000).
            offset: Skip this many results.
            from_date_time: RFC3339 UTC start time
                (e.g. "2025-01-01T00:00:00Z"). Defaults to 24h ago.
            to_date_time: RFC3339 UTC end time. Defaults to now.
            consuming_user: Filter by consuming usernames (case-insensitive).
                Pass a single string or a list of strings.
            consuming_user_email: Filter by consuming user emails.
                Pass a single string or a list of strings.
            query_id: Filter by specific query IDs.
                Pass a single string or a list of strings.
            sidecar_id: Filter by sidecar IDs.
                Pass a single string or a list of strings.
            sidecar_instance_id: Filter by sidecar instance IDs.
                Pass a single string or a list of strings.
            table_name: Filter by table names.
                Pass a single string or a list of strings.
            schema_name: Filter by schema names.
                Pass a single string or a list of strings.
            database_name: Filter by database names.
                Pass a single string or a list of strings.
            column_name: Filter by column names.
                Pass a single string or a list of strings.
            statement_type: Filter by statement types.
                Pass a single string or a list of strings.
            statement_text_contains: Case-insensitive substring
                match on SQL text. A literal match: % and _ match
                themselves, not as wildcards.
            order_by: "asc" or "desc" (default "desc").
            sort_by: "event_time" or "rows_accessed" (default "event_time").
            repo_name: Filter by repository (connection) names. Distinct
                from database_name, which matches each column's database.
                Pass a single string or a list of strings.
            filter_tree: Optional filter, as a dict or JSON string, in the
                same format as `create_dam_rule`'s filter_tree. It is ANDed
                with the other filters. A node is a junction
                {"op": "and"|"or", "children": [nodes]} or a leaf
                {"op": ..., "dimension": ..., <value field>}: eq, neq,
                contains, regex, cidr take "string_value"; in takes
                "list_value"; gt, gte, lt, lte take "number_value"; range
                takes "range": {"min", "max"}; between takes "between":
                {"start": "HH:MM", "end": "HH:MM"} on time_of_day;
                key_exists takes "string_value" (the key) and key_eq takes
                "key_eq": {"key", "value"}, on map dimensions; exists takes
                no value. Dimensions include user, database, schema,
                table, column, statement_type, statement_text, event_name
                and time_of_day; `create_dam_rule` lists them all.
            timezone: IANA timezone for time_of_day leaves, e.g.
                "America/New_York". Required when filter_tree has a
                time_of_day leaf, and refused otherwise.
        """
        def _as_list(val):
            return val if isinstance(val, list) else [val]

        settings = get_settings()
        params = {}
        if limit is not None:
            params["limit"] = limit
        if offset is not None:
            params["offset"] = offset
        if from_date_time is not None:
            params["from_date_time"] = from_date_time
        if to_date_time is not None:
            params["to_date_time"] = to_date_time
        for name, value in {
            "consuming_user": consuming_user,
            "consuming_user_email": consuming_user_email,
            "query_id": query_id,
            "sidecar_id": sidecar_id,
            "sidecar_instance_id": sidecar_instance_id,
            "table_name": table_name,
            "schema_name": schema_name,
            "database_name": database_name,
            "column_name": column_name,
            "statement_type": statement_type,
            "repo_name": repo_name,
        }.items():
            value = _filter_value(value)
            if value is not None:
                params[name] = _as_list(value)
        # Not trimmed: spaces count in a substring match, such as " FROM ".
        if statement_text_contains is not None:
            params["statement_text_contains"] = statement_text_contains
        if order_by is not None:
            params["order_by"] = order_by
        if sort_by is not None:
            params["sort_by"] = sort_by
        body = _filter_body(filter_tree, timezone)

        response = await audit.search_audits(settings.auth, params, body)
        data = _started(response, "The audit search")
        return {"success": True, "data": data, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_audit_results(
            search_uuid: str,
            limit: int | None = None,
            next_page_token: str | None = None
            ) -> dict:
        """Get results from a previously triggered audit search.

        `status` is "running" while the search is still going: there are no
        results yet, so wait a few seconds and call again. Only "complete"
        with an empty list means nothing matched.

        Args:
            search_uuid: UUID returned by `search_audits`.
            limit: Max results per page (default 250, max 250).
            next_page_token: Pagination token from a prior call.
        """
        settings = get_settings()
        params = {}
        if limit is not None:
            params["limit"] = limit
        if next_page_token is not None:
            params["next_page_token"] = next_page_token

        response = await audit.get_audit_results(
                settings.auth, search_uuid, params)
        data = _results(response, "Reading the audit results", "audits")
        return {"success": True, "data": data, "error": None}

    @mcp.tool()
    @log_tool
    async def search_system_audits(
            category: str,
            limit: int | None = None,
            offset: int | None = None,
            wait: int | None = None,
            from_date_time: str | None = None,
            to_date_time: str | None = None
            ) -> dict:
        """Search ALTR platform system audits.

        Starts a query against system audit logs and waits up to `wait`
        milliseconds for it. `status` "complete" means the results are in
        this response. "running" means there are none yet: pass the token
        to `get_system_audit_results` after a few seconds.

        The time range may be at most one week. When `moreData` is true,
        get the next page by searching again with `offset` raised by
        `limit`. Set from_date_time and to_date_time when paging, since the
        defaults move with the current time and would shift the pages.

        Args:
            category: Audit category. Values: "API Keys", "Locks",
                "Data", "Administrators", "Thresholds", "Anomalies",
                "Applications", "User Groups", "Data Sources",
                "Row Access Policy", "Unified Access Policy",
                "Access Requests", "Access Management Policy",
                "Impersonation Policy", "Access Tokens", "Repo Config",
                "Agent Config", "Audit Report", "DAM Alerting",
                "Notification Integration", "ALTR Shield", "AI Assistant",
                "Service User", "Classification", "Auto Tagging",
                "Key Management".
            limit: Max results (1-100, default 50).
            offset: Results to skip (default 0).
            wait: Milliseconds to wait for results (-1 to 1000,
                default 100). Set to -1 to return immediately with token.
            from_date_time: ISO 8601 UTC start time. Defaults to 48h ago.
            to_date_time: ISO 8601 UTC end time. Defaults to now.
        """
        settings = get_settings()
        params = {"category": category}
        if limit is not None:
            params["limit"] = limit
        if offset is not None:
            params["offset"] = offset
        if wait is not None:
            params["wait"] = wait
        if from_date_time is not None:
            params["from"] = from_date_time
        if to_date_time is not None:
            params["to"] = to_date_time

        response = await audit.search_system_audits(settings.auth, params)
        data = _results(
                response, "The system audit search", "data", nested=True)
        return {"success": True, "data": data, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_system_audit_results(token: str) -> dict:
        """Get results from a system audit query.

        `status` is "running" while the query is still going: there are no
        results yet, so wait a few seconds and call again with the same
        token. The token always returns the same page. When `moreData` is
        true, call `search_system_audits` with a higher `offset`.

        Args:
            token: Token from `search_system_audits`, valid for one hour.
        """
        settings = get_settings()
        response = await audit.get_system_audit_results(settings.auth, token)
        data = _results(
                response, "Reading the system audit results", "data", nested=True)
        return {"success": True, "data": data, "error": None}

    @mcp.tool()
    @log_tool
    async def search_query_audits(
            limit: int | None = None,
            offset: int | None = None,
            from_date_time: str | None = None,
            to_date_time: str | None = None,
            executing_role: str | None = None,
            executing_user: str | None = None,
            query_id: str | None = None,
            policy_tag_name: str | None = None,
            policy_tag_value: str | None = None,
            policy_column_database_name: str | None = None,
            policy_column_schema_name: str | None = None,
            policy_column_table_name: str | None = None,
            policy_column_name: str | None = None,
            order_by: str | None = None,
            sort_by: str | None = None,
            filter_tree: str | dict | None = None,
            timezone: str | None = None
            ) -> dict:
        """Search Snowflake query audits (tag and column masking).

        Triggers an async search and returns a search_uuid (valid 30 days).
        Use `get_query_audit_results` with the search_uuid to retrieve
        results. All filters are combined with AND logic. Spaces around a
        filter value are trimmed, and a blank value is ignored.

        Use this for Snowflake tag-based or column-based masking audits.
        For sidecar proxy audits, use `search_audits` instead.

        Args:
            limit: Max results (default 10000, max 10000).
            offset: Skip this many results.
            from_date_time: RFC3339 UTC start time
                (e.g. "2025-01-01T00:00:00Z"). Defaults to 24h ago.
            to_date_time: RFC3339 UTC end time. Must not be in the future.
                Defaults to now.
            executing_role: Filter by role executing
                the query (case-insensitive).
            executing_user: Filter by user executing
                the query (case-insensitive).
            query_id: Filter by query identifier
                (case-insensitive, at most 255 characters).
            policy_tag_name: Filter by policy tag name
                (case-insensitive).
            policy_tag_value: Filter by policy tag value
                (case-insensitive).
            policy_column_database_name: Filter by
                database name (case-insensitive).
            policy_column_schema_name: Filter by schema
                name (case-insensitive).
            policy_column_table_name: Filter by table name (case-insensitive).
            policy_column_name: Filter by column name (case-insensitive).
            order_by: "asc" or "desc" (default "desc").
            sort_by: "event_time" or "rows_accessed" (default "event_time").
            filter_tree: Optional filter, as a dict or JSON string, in the
                same format as `create_dam_rule`'s filter_tree. It is ANDed
                with the other filters. A node is a junction
                {"op": "and"|"or", "children": [nodes]} or a leaf
                {"op": ..., "dimension": ..., <value field>}: eq, neq,
                contains, regex, cidr take "string_value"; in takes
                "list_value"; gt, gte, lt, lte take "number_value"; range
                takes "range": {"min", "max"}; between takes "between":
                {"start": "HH:MM", "end": "HH:MM"} on time_of_day;
                key_exists takes "string_value" (the key) and key_eq takes
                "key_eq": {"key", "value"}, on map dimensions; exists takes
                no value. Query audits accept only these dimensions: user,
                database, schema, table, column, statement_type,
                statement_text, event_name, time_of_day and snowflake_role.
            timezone: IANA timezone for time_of_day leaves, e.g.
                "America/New_York". Required when filter_tree has a
                time_of_day leaf, and refused otherwise.
        """
        settings = get_settings()
        params = {}
        if limit is not None:
            params["limit"] = limit
        if offset is not None:
            params["offset"] = offset
        if from_date_time is not None:
            params["from_date_time"] = from_date_time
        if to_date_time is not None:
            params["to_date_time"] = to_date_time
        for name, value in {
            "executing_role": executing_role,
            "executing_user": executing_user,
            "query_id": query_id,
            "policy_tag_name": policy_tag_name,
            "policy_tag_value": policy_tag_value,
            "policy_column_database_name": policy_column_database_name,
            "policy_column_schema_name": policy_column_schema_name,
            "policy_column_table_name": policy_column_table_name,
            "policy_column_name": policy_column_name,
        }.items():
            value = _filter_value(value)
            if value is not None:
                params[name] = value
        if order_by is not None:
            params["order_by"] = order_by
        if sort_by is not None:
            params["sort_by"] = sort_by
        body = _filter_body(filter_tree, timezone)

        response = await audit.search_query_audits(settings.auth, params, body)
        data = _started(response, "The query audit search")
        return {"success": True, "data": data, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def get_query_audit_results(
            search_uuid: str,
            limit: int | None = None,
            next_page_token: str | None = None
            ) -> dict:
        """Get results from a previously triggered query audit search.

        `status` is "running" while the search is still going: there are no
        results yet, so wait a few seconds and call again. Only "complete"
        with an empty list means nothing matched.

        Use this to retrieve results from `search_query_audits`.
        For sidecar audit results, use `get_audit_results` instead.

        Args:
            search_uuid: UUID returned by `search_query_audits`.
            limit: Max results per page (default 250, max 250).
            next_page_token: Pagination token from a prior call.
        """
        settings = get_settings()
        params = {}
        if limit is not None:
            params["limit"] = limit
        if next_page_token is not None:
            params["next_page_token"] = next_page_token

        response = await audit.get_query_audit_results(
                settings.auth, search_uuid, params)
        data = _results(
                response, "Reading the query audit results", "query_audits")
        return {"success": True, "data": data, "error": None}
