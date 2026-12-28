"""Integration tests for critical tokenization tools
(altr_mcp/tools/critical_tokenization.py).

Tests the critical tokenization tools using pytest-httpx to mock HTTP
responses. Mirrors the vault tokenization test structure since both APIs
share the same field000/fieldNNN encoding and tool shape.
"""
import json

import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pytest_httpx import HTTPXMock

from altr_mcp.tools.critical_tokenization import register
from tests.integration.conftest import get_tool


@pytest.fixture
def mcp():
    _mcp = FastMCP("test")
    register(_mcp)
    return _mcp


def _ok(fields: dict) -> dict:
    """Wrap field dict in the API's {"data": {...}, "success": True} envelope."""
    return {"data": fields, "success": True}


# ── critical_tokenize ────────────────────────────────────────────────────────

async def test_critical_tokenize_happy_path(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "token_abc123"}))
    fn = await get_tool(mcp, "critical_tokenize")
    result = await fn(values={"ssn": "123-45-6789"})
    assert result["success"] is True
    assert result["error"] is None
    assert result["data"] == {"ssn": "token_abc123"}


async def test_critical_tokenize_multiple_values(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({
        "field000": "token_t1",
        "field001": "token_t2",
    }))
    fn = await get_tool(mcp, "critical_tokenize")
    result = await fn(values={"ssn": "123-45-6789", "email": "a@b.com"})
    assert result["data"] == {"ssn": "token_t1", "email": "token_t2"}


async def test_critical_tokenize_deterministic_header(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "token_det1"}))
    fn = await get_tool(mcp, "critical_tokenize")
    await fn(values={"ssn": "123-45-6789"}, deterministic=True)
    assert httpx_mock.get_request().headers.get("x-altr-determinism") == "true"


async def test_critical_tokenize_non_deterministic_default(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "token_rnd1"}))
    fn = await get_tool(mcp, "critical_tokenize")
    await fn(values={"ssn": "123-45-6789"})
    assert httpx_mock.get_request().headers.get("x-altr-determinism") == "false"


async def test_critical_tokenize_uses_post(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "token_t1"}))
    fn = await get_tool(mcp, "critical_tokenize")
    await fn(values={"k": "v"})
    assert httpx_mock.get_request().method == "POST"


# ── critical_detokenize ──────────────────────────────────────────────────────

async def test_critical_detokenize_happy_path(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "123-45-6789"}))
    fn = await get_tool(mcp, "critical_detokenize")
    result = await fn(tokens={"ssn": "token_abc123"})
    assert result["success"] is True
    assert result["data"] == {"ssn": "123-45-6789"}


async def test_critical_detokenize_uses_put(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "plaintext"}))
    fn = await get_tool(mcp, "critical_detokenize")
    await fn(tokens={"k": "token_t"})
    assert httpx_mock.get_request().method == "PUT"


# ── critical_partial_detokenize ──────────────────────────────────────────────

async def test_critical_partial_detokenize_happy_path(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({
        "field000": "123-45-6789",
        "field001": "already-plain",
    }))
    fn = await get_tool(mcp, "critical_partial_detokenize")
    result = await fn(values={"ssn": "token_t1", "name": "already-plain"})
    assert result["success"] is True
    assert result["data"]["ssn"] == "123-45-6789"
    assert result["data"]["name"] == "already-plain"


async def test_critical_partial_detokenize_url_contains_partial(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "plain"}))
    fn = await get_tool(mcp, "critical_partial_detokenize")
    await fn(values={"k": "token_t"})
    assert "partial" in str(httpx_mock.get_request().url)


# ── critical_delete_tokens ───────────────────────────────────────────────────

async def test_critical_delete_tokens_happy_path(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json={"unprocessed": [], "success": True})
    fn = await get_tool(mcp, "critical_delete_tokens")
    result = await fn(tokens={"ssn": "token_t1"})
    assert result == {"success": True, "data": {"unprocessed": [], "success": True},
                      "error": None}


async def test_critical_delete_tokens_url_contains_delete(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json={"unprocessed": [], "success": True})
    fn = await get_tool(mcp, "critical_delete_tokens")
    await fn(tokens={"k": "token_t"})
    assert "delete" in str(httpx_mock.get_request().url)


async def test_critical_delete_names_the_callers_keys_that_failed(
        httpx_mock: HTTPXMock, test_env, mcp):
    """A partial failure is a 200 with success false; it must not read as success."""
    httpx_mock.add_response(json={"unprocessed": [{
        "field001": "token_t2", "message": "Internal Server Error", "statusCode": "500"}],
        "success": False})
    fn = await get_tool(mcp, "critical_delete_tokens")
    with pytest.raises(ToolError) as exc:
        await fn(tokens={"ssn": "token_t1", "email": "token_t2"})
    message = str(exc.value)
    assert "1 of 2 tokens" in message
    assert "email (Internal Server Error, HTTP 500)" in message
    assert "token_t2" not in message


# ── errors ───────────────────────────────────────────────────────────────────
#
# Every failure raises, so a failed call can't read as a result.

async def test_critical_tokenize_error_raises_the_api_message(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(status_code=400, json={
        "data": {"message": "Bad Request", "statusCode": 400}, "success": False})
    fn = await get_tool(mcp, "critical_tokenize")
    with pytest.raises(ToolError, match="Critical tokenize failed: HTTP 400: Bad Request"):
        await fn(values={"ssn": "123-45-6789"})


async def test_critical_error_without_a_body_raises_the_status(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(status_code=404)
    fn = await get_tool(mcp, "critical_detokenize")
    with pytest.raises(ToolError, match="Critical detokenize failed: HTTP 404"):
        await fn(tokens={"ssn": "token_t1"})


async def test_critical_non_json_body_raises(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(
        content=b"<html>Bad Gateway</html>",
        headers={"Content-Type": "text/html"},
    )
    fn = await get_tool(mcp, "critical_detokenize")
    with pytest.raises(ToolError, match="unexpected response"):
        await fn(tokens={"ssn": "token_t1"})


async def test_critical_unenveloped_body_raises(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json={"success": True, "unexpected": "shape"})
    fn = await get_tool(mcp, "critical_detokenize")
    with pytest.raises(ToolError, match="unexpected response"):
        await fn(tokens={"ssn": "token_t1"})


async def test_critical_random_tokenize_is_not_retried(
        httpx_mock: HTTPXMock, retry_env, mcp):
    """A retried random tokenize would mint a second set of tokens."""
    httpx_mock.add_response(status_code=503)
    fn = await get_tool(mcp, "critical_tokenize")
    with pytest.raises(ToolError, match="HTTP 503 \\(not retried\\)"):
        await fn(values={"ssn": "123-45-6789"})
    assert len(httpx_mock.get_requests()) == 1


async def test_critical_deterministic_tokenize_is_retried(
        httpx_mock: HTTPXMock, retry_env, mcp):
    httpx_mock.add_response(status_code=503)
    httpx_mock.add_response(json=_ok({"field000": "token_t1"}))
    fn = await get_tool(mcp, "critical_tokenize")
    result = await fn(values={"ssn": "123-45-6789"}, deterministic=True)
    assert result["data"] == {"ssn": "token_t1"}
    assert len(httpx_mock.get_requests()) == 2


async def test_critical_detokenize_retry_exhaustion_raises(
        httpx_mock: HTTPXMock, retry_env, mcp):
    httpx_mock.add_response(status_code=500)
    httpx_mock.add_response(status_code=500)
    fn = await get_tool(mcp, "critical_detokenize")
    with pytest.raises(ToolError, match="Retry exhausted"):
        await fn(tokens={"ssn": "token_t1"})


async def test_critical_delete_all_failed_does_not_say_others_were_deleted(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json={"unprocessed": [{
        "field000": "token_t1", "message": "Internal Server Error", "statusCode": "500"}],
        "success": False})
    fn = await get_tool(mcp, "critical_delete_tokens")
    with pytest.raises(ToolError) as exc:
        await fn(tokens={"ssn": "token_t1"})
    assert "1 of 1 tokens: ssn" in str(exc.value)
    assert "others were deleted" not in str(exc.value)


async def test_critical_json_error_without_a_message_is_not_quoted(
        httpx_mock: HTTPXMock, test_env, mcp):
    """A JSON error body without a message may echo the request's values."""
    httpx_mock.add_response(status_code=400, json={"data": {"field000": "123-45-6789"}})
    fn = await get_tool(mcp, "critical_tokenize")
    with pytest.raises(ToolError) as exc:
        await fn(values={"ssn": "123-45-6789"})
    assert "HTTP 400" in str(exc.value)
    assert "123-45-6789" not in str(exc.value)


# ── limits ───────────────────────────────────────────────────────────────────

TOOLS = [
    "critical_tokenize", "critical_detokenize",
    "critical_partial_detokenize", "critical_delete_tokens",
]


def _arg(tool):
    return "values" if "tokenize" in tool and "detokenize" not in tool \
        or "partial" in tool else "tokens"


@pytest.mark.parametrize("tool", TOOLS)
async def test_critical_refuses_a_value_over_the_limit_before_calling(
        httpx_mock: HTTPXMock, test_env, mcp, tool):
    """The API refuses the whole batch; the tool names the key, not the value."""
    fn = await get_tool(mcp, tool)
    with pytest.raises(ToolError) as error:
        await fn(**{_arg(tool): {"ssn": "secret" + "x" * 123, "zip": "12345"}})
    message = json.loads(str(error.value))["error"]
    assert message.endswith("The value for 'ssn' is 129 characters; the limit is 128.")
    assert "secret" not in message
    assert httpx_mock.get_requests() == []


@pytest.mark.parametrize("tool", TOOLS)
async def test_critical_refuses_an_empty_value_before_calling(
        httpx_mock: HTTPXMock, test_env, mcp, tool):
    fn = await get_tool(mcp, tool)
    with pytest.raises(ToolError, match="The value for 'ssn' is empty."):
        await fn(**{_arg(tool): {"ssn": ""}})
    assert httpx_mock.get_requests() == []


async def test_critical_tokenize_sends_a_value_at_the_limit(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "tok"}))
    fn = await get_tool(mcp, "critical_tokenize")
    await fn(values={"ssn": "é" * 128})
    assert len(httpx_mock.get_requests()) == 1


@pytest.mark.parametrize("tool", TOOLS)
async def test_critical_refuses_a_batch_outside_1_to_1024_values_before_calling(
        httpx_mock: HTTPXMock, test_env, mcp, tool):
    fn = await get_tool(mcp, tool)
    with pytest.raises(ToolError, match="Pass 1 to 1024 values a call; got 1025."):
        await fn(**{_arg(tool): {f"k{i}": "tok" for i in range(1025)}})
    with pytest.raises(ToolError, match="got 0."):
        await fn(**{_arg(tool): {}})
    assert httpx_mock.get_requests() == []


@pytest.mark.parametrize("tool", TOOLS)
async def test_critical_sends_128_characters_on_every_tool(
        httpx_mock: HTTPXMock, test_env, mcp, tool):
    """The limit counts characters, not bytes: 128 "é" are 256 bytes."""
    body = ({"unprocessed": [], "success": True} if tool == "critical_delete_tokens"
            else _ok({"field000": "tok"}))
    httpx_mock.add_response(json=body)
    fn = await get_tool(mcp, tool)
    await fn(**{_arg(tool): {"ssn": "é" * 128}})
    assert len(httpx_mock.get_requests()) == 1
