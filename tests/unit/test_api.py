"""Canonical tests for utils/api.py response-shape handling.

All MCP tools wrap a single helper, ``api.request``, which is the only place
that turns an HTTP response into the ``{success, data/raw, ...}`` dict every
tool returns. These tests pin that shared behavior in ONE place so the
per-tool integration suites don't each re-test it. Retry/backoff mechanics
live in test_retry.py; this file covers body decoding and error shaping.
"""
import httpx
import pytest
from pytest_httpx import HTTPXMock

from altr_mcp.utils import api
from altr_mcp.utils.api import request


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("ORG_ID", "test-org")
    monkeypatch.setenv("MAPI_KEY", "test-key")
    monkeypatch.setenv("MAPI_SECRET", "test-secret")
    monkeypatch.setenv("DISABLE_RETRY", "true")


@pytest.fixture
def retry_env(env, monkeypatch):
    """env, but with retry enabled and the backoff patched out."""
    monkeypatch.setenv("DISABLE_RETRY", "false")
    monkeypatch.setenv("MAX_RETRIES", "2")

    async def _no_wait(seconds):
        pass

    monkeypatch.setattr(api, "_async_sleep", _no_wait)


async def test_dict_json_returned_as_is(httpx_mock: HTTPXMock, env):
    """A JSON object body is returned verbatim."""
    httpx_mock.add_response(json={"success": True, "data": {"k": "v"}})
    result = await request("GET", "https://api.example.com/x", None, {})
    assert result == {"success": True, "data": {"k": "v"}}


async def test_with_status_adds_the_status_code(httpx_mock: HTTPXMock, env):
    """A 202 can carry the same body as a 200, so the caller asks for the code."""
    httpx_mock.add_response(status_code=202, json={"audits": []})
    result = await request(
        "GET", "https://api.example.com/x", None, {}, with_status=True)
    assert result == {"audits": [], "status_code": 202}


async def test_non_dict_json_is_wrapped(httpx_mock: HTTPXMock, env):
    """A JSON array (non-dict) body is wrapped under a data key."""
    httpx_mock.add_response(json=[{"id": 1}, {"id": 2}])
    result = await request("GET", "https://api.example.com/x", None, {})
    assert result["success"] is True
    assert result["data"] == [{"id": 1}, {"id": 2}]


async def test_invalid_json_falls_back_to_raw_text(httpx_mock: HTTPXMock, env):
    """A non-JSON body (e.g. an HTML error page) surfaces as raw text."""
    httpx_mock.add_response(
        content=b"<html>Bad Gateway</html>",
        headers={"Content-Type": "text/html"},
    )
    result = await request("GET", "https://api.example.com/x", None, {})
    assert result["success"] is True
    assert result["raw"] == "<html>Bad Gateway</html>"


async def test_empty_body_returns_raw_none(httpx_mock: HTTPXMock, env):
    """A 204/empty body returns success with raw=None."""
    httpx_mock.add_response(status_code=204, content=b"")
    result = await request("DELETE", "https://api.example.com/x", None, {})
    assert result["success"] is True
    assert result["raw"] is None


async def test_4xx_returns_success_false_dict(httpx_mock: HTTPXMock, env):
    """A non-retryable 4xx returns a {success: False} dict (never raises)."""
    httpx_mock.add_response(status_code=404)
    result = await request("GET", "https://api.example.com/x", None, {})
    assert result["success"] is False
    assert result["status_code"] == 404


async def test_transport_error_is_shaped_not_raised(
        httpx_mock: HTTPXMock, env):
    """A transport failure returns {success: False} rather than propagating.

    Covers the generic `except Exception` arm: httpx raises ConnectError
    before any response exists, so the HTTPStatusError handling above it
    never sees it. Tools rely on request() never raising.
    """
    httpx_mock.add_exception(httpx.ConnectError("name resolution failed"))
    result = await request("GET", "https://api.example.com/x", None, {})
    assert result["success"] is False
    assert result["message"].startswith("ConnectError:")


async def test_transport_error_on_the_retry_path(
        httpx_mock: HTTPXMock, retry_env):
    """The retry path has its own generic handler; it shapes errors too."""
    httpx_mock.add_exception(httpx.ConnectError("boom"), is_reusable=True)
    result = await request("GET", "https://api.example.com/x", None, {})
    assert result["success"] is False
    assert "ConnectError" in result["message"]


async def test_non_numeric_retry_after_falls_back_to_backoff(
        httpx_mock: HTTPXMock, retry_env):
    """A Retry-After that is not a number must not break the retry.

    The header is parsed with float(); an HTTP-date value raises ValueError,
    which is swallowed so exponential backoff still applies.
    """
    httpx_mock.add_response(
        status_code=429,
        headers={"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"},
        is_reusable=True,
    )
    result = await request("GET", "https://api.example.com/x", None, {})
    assert result["success"] is False
    assert result["status_code"] == 429


async def test_message_less_exception_is_named_without_a_dangling_colon(
        httpx_mock: HTTPXMock, env):
    """An exception with no message is reported as its type alone.

    httpx's timeout exceptions stringify to "", so the old unconditional
    f"{type}: {str(e)}" produced a bare "PoolTimeout: " -- a colon with
    nothing after it. PoolTimeout is the one an operator is newly likely to
    see, since the connection pool is now shared.
    """
    httpx_mock.add_exception(httpx.PoolTimeout(""))
    result = await request("GET", "https://api.example.com/x", None, {})
    assert result["success"] is False
    assert result["message"] == "PoolTimeout"


async def test_a_dict_paging_key_is_sent_as_json(httpx_mock: HTTPXMock, env):
    """httpx would send Python's repr, single quotes and all, which the API rejects."""
    httpx_mock.add_response(json={"success": True, "data": {}})
    key = {"PK": {"S": "ORG#x#POLICY"}, "SK": {"S": "TAG#y"}}
    params = {"limit": 5, "exclusive_start_key": key}
    await request("GET", "https://api.example.com/x", None, params)

    sent = httpx_mock.get_requests()[0].url.params
    assert sent["exclusive_start_key"] == (
        '{"PK":{"S":"ORG#x#POLICY"},"SK":{"S":"TAG#y"}}')
    assert sent["limit"] == "5"
    assert params["exclusive_start_key"] is key  # the caller's dict is untouched


async def test_a_string_paging_key_is_sent_as_given(httpx_mock: HTTPXMock, env):
    httpx_mock.add_response(json={"success": True, "data": {}})
    await request("GET", "https://api.example.com/x", None,
                  {"exclusive_start_key": '{"id":"a"}'})
    assert httpx_mock.get_requests()[0].url.params[
        "exclusive_start_key"] == '{"id":"a"}'
