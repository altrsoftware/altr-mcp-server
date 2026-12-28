"""Integration tests for vault tokenization tools
(altr_mcp/tools/vault_tokenization.py).

Tests the vault tokenization tools using pytest-httpx to mock HTTP
responses.
Verifies key translation (field000/field001 ↔ user-supplied key names) and
the {success, data, error} response shape.
"""
import json

import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pytest_httpx import HTTPXMock

from altr_mcp.tools.vault_tokenization import register
from tests.integration.conftest import get_tool


@pytest.fixture
def mcp():
    _mcp = FastMCP("test")
    register(_mcp)
    return _mcp


def _ok(fields: dict) -> dict:
    """Wrap field dict in the API's {"data": {...}, "success": True} envelope."""
    return {"data": fields, "success": True}


# ── vault_tokenize ───────────────────────────────────────────────────────────

async def test_vault_tokenize_happy_path(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "vaultd_tok1"}))
    fn = await get_tool(mcp, "vault_tokenize")
    result = await fn(values={"ssn": "123-45-6789"})
    assert result["success"] is True
    assert result["error"] is None
    assert result["data"] == {"ssn": "vaultd_tok1"}


async def test_vault_tokenize_multiple_values(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({
        "field000": "vaultd_tok1",
        "field001": "vaultd_tok2",
    }))
    fn = await get_tool(mcp, "vault_tokenize")
    result = await fn(values={"ssn": "123-45-6789", "email": "a@b.com"})
    assert result["success"] is True
    assert result["data"] == {"ssn": "vaultd_tok1", "email": "vaultd_tok2"}


async def test_vault_tokenize_deterministic_header(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "vaultd_det1"}))
    fn = await get_tool(mcp, "vault_tokenize")
    result = await fn(values={"ssn": "123-45-6789"}, deterministic=True)
    assert result["success"] is True
    request = httpx_mock.get_request()
    assert request.headers.get("x-altr-determinism") == "true"


async def test_vault_tokenize_non_deterministic_header(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "vaultd_rnd1"}))
    fn = await get_tool(mcp, "vault_tokenize")
    await fn(values={"ssn": "123-45-6789"}, deterministic=False)
    request = httpx_mock.get_request()
    assert request.headers.get("x-altr-determinism") == "false"


async def test_vault_tokenize_uses_post(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "vaultd_tok1"}))
    fn = await get_tool(mcp, "vault_tokenize")
    await fn(values={"k": "v"})
    assert httpx_mock.get_request().method == "POST"


# ── vault_detokenize ─────────────────────────────────────────────────────────

async def test_vault_detokenize_happy_path(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "123-45-6789"}))
    fn = await get_tool(mcp, "vault_detokenize")
    result = await fn(tokens={"ssn": "vaultd_tok1"})
    assert result["success"] is True
    assert result["data"] == {"ssn": "123-45-6789"}


async def test_vault_detokenize_multiple(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({
        "field000": "123-45-6789",
        "field001": "alice@example.com",
    }))
    fn = await get_tool(mcp, "vault_detokenize")
    result = await fn(tokens={"ssn": "vaultd_tok1", "email": "vaultd_tok2"})
    assert result["data"] == {
        "ssn": "123-45-6789", "email": "alice@example.com"
    }


async def test_vault_detokenize_uses_put(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "plaintext"}))
    fn = await get_tool(mcp, "vault_detokenize")
    await fn(tokens={"k": "vaultd_tok"})
    assert httpx_mock.get_request().method == "PUT"


# ── vault_partial_detokenize ─────────────────────────────────────────────────

async def test_vault_partial_detokenize_happy_path(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({
        "field000": "123-45-6789",
        "field001": "already-plain",
    }))
    fn = await get_tool(mcp, "vault_partial_detokenize")
    result = await fn(values={"ssn": "vaultd_tok1", "name": "already-plain"})
    assert result["success"] is True
    assert result["data"]["ssn"] == "123-45-6789"
    assert result["data"]["name"] == "already-plain"


async def test_vault_partial_detokenize_url_contains_partial(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "plain"}))
    fn = await get_tool(mcp, "vault_partial_detokenize")
    await fn(values={"k": "vaultd_tok"})
    assert "partial" in str(httpx_mock.get_request().url)


# ── vault_delete_tokens ──────────────────────────────────────────────────────

async def test_vault_delete_tokens_happy_path(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"ok": True}))
    fn = await get_tool(mcp, "vault_delete_tokens")
    result = await fn(tokens={"ssn": "vaultd_tok1"})
    assert result == {"success": True, "data": {"ok": True}, "error": None}


async def test_vault_delete_tokens_url_contains_delete(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"ok": True}))
    fn = await get_tool(mcp, "vault_delete_tokens")
    await fn(tokens={"k": "vaultd_tok"})
    assert "delete" in str(httpx_mock.get_request().url)


# ── errors ───────────────────────────────────────────────────────────────────
#
# Every failure raises, so a failed call can't read as a result.

async def test_vault_tokenize_error_raises_the_api_message(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(status_code=400, json={
        "data": {"message": "Bad Request", "statusCode": 400}, "success": False})
    fn = await get_tool(mcp, "vault_tokenize")
    with pytest.raises(ToolError, match="Vault tokenize failed: HTTP 400: Bad Request"):
        await fn(values={"ssn": "123-45-6789"})


async def test_vault_error_without_a_body_raises_the_status(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(status_code=404)
    fn = await get_tool(mcp, "vault_detokenize")
    with pytest.raises(ToolError, match="Vault detokenize failed: HTTP 404"):
        await fn(tokens={"ssn": "vaultd_tok1"})


async def test_vault_non_json_body_raises(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(
        content=b"<html>Bad Gateway</html>",
        headers={"Content-Type": "text/html"},
    )
    fn = await get_tool(mcp, "vault_detokenize")
    with pytest.raises(ToolError, match="unexpected response"):
        await fn(tokens={"ssn": "vaultd_tok1"})


async def test_vault_unenveloped_body_raises(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json={"success": True, "unexpected": "shape"})
    fn = await get_tool(mcp, "vault_detokenize")
    with pytest.raises(ToolError, match="unexpected response"):
        await fn(tokens={"ssn": "vaultd_tok1"})


async def test_vault_random_tokenize_is_not_retried(
        httpx_mock: HTTPXMock, retry_env, mcp):
    """A retried random tokenize would mint a second set of tokens."""
    httpx_mock.add_response(status_code=503)
    fn = await get_tool(mcp, "vault_tokenize")
    with pytest.raises(ToolError, match="HTTP 503 \\(not retried\\)"):
        await fn(values={"ssn": "123-45-6789"})
    assert len(httpx_mock.get_requests()) == 1


async def test_vault_deterministic_tokenize_is_retried(
        httpx_mock: HTTPXMock, retry_env, mcp):
    httpx_mock.add_response(status_code=503)
    httpx_mock.add_response(json=_ok({"field000": "vaultd_tok1"}))
    fn = await get_tool(mcp, "vault_tokenize")
    result = await fn(values={"ssn": "123-45-6789"}, deterministic=True)
    assert result["data"] == {"ssn": "vaultd_tok1"}
    assert len(httpx_mock.get_requests()) == 2


async def test_vault_detokenize_retry_exhaustion_raises(
        httpx_mock: HTTPXMock, retry_env, mcp):
    httpx_mock.add_response(status_code=500)
    httpx_mock.add_response(status_code=500)
    fn = await get_tool(mcp, "vault_detokenize")
    with pytest.raises(ToolError, match="Retry exhausted"):
        await fn(tokens={"ssn": "vaultd_tok1"})


# ── limits ───────────────────────────────────────────────────────────────────

TOOLS = [
    "vault_tokenize", "vault_detokenize",
    "vault_partial_detokenize", "vault_delete_tokens",
]


def _arg(tool):
    return "values" if "tokenize" in tool and "detokenize" not in tool \
        or "partial" in tool else "tokens"


async def test_vault_tokenize_refuses_a_value_over_the_limit_before_calling(
        httpx_mock: HTTPXMock, test_env, mcp):
    """The API refuses the whole batch; the tool names the key, not the value."""
    fn = await get_tool(mcp, "vault_tokenize")
    with pytest.raises(ToolError) as error:
        await fn(values={"ssn": "secret" + "é" * 62, "zip": "12345"})
    message = json.loads(str(error.value))["error"]
    assert message.endswith("The value for 'ssn' is 130 bytes; the limit is 128.")
    assert "secret" not in message
    assert httpx_mock.get_requests() == []


async def test_vault_tokenize_refuses_an_empty_value_before_calling(
        httpx_mock: HTTPXMock, test_env, mcp):
    fn = await get_tool(mcp, "vault_tokenize")
    with pytest.raises(ToolError, match="The value for 'ssn' is empty."):
        await fn(values={"ssn": ""})
    assert httpx_mock.get_requests() == []


async def test_vault_tokenize_sends_a_value_at_the_limit(
        httpx_mock: HTTPXMock, test_env, mcp):
    httpx_mock.add_response(json=_ok({"field000": "tok"}))
    fn = await get_tool(mcp, "vault_tokenize")
    await fn(values={"ssn": "x" * 128})
    assert len(httpx_mock.get_requests()) == 1


@pytest.mark.parametrize("tool", TOOLS)
async def test_vault_refuses_a_batch_outside_1_to_1024_values_before_calling(
        httpx_mock: HTTPXMock, test_env, mcp, tool):
    fn = await get_tool(mcp, tool)
    with pytest.raises(ToolError, match="Pass 1 to 1024 values a call; got 1025."):
        await fn(**{_arg(tool): {f"k{i}": "tok" for i in range(1025)}})
    with pytest.raises(ToolError, match="got 0."):
        await fn(**{_arg(tool): {}})
    assert httpx_mock.get_requests() == []


async def test_vault_partial_detokenize_passes_an_empty_value_through(
        httpx_mock: HTTPXMock, test_env, mcp):
    """Only tokenize values have a size limit; the API passes plaintext back."""
    httpx_mock.add_response(json=_ok({"field000": ""}))
    fn = await get_tool(mcp, "vault_partial_detokenize")
    result = await fn(values={"note": ""})
    assert result["data"] == {"note": ""}


@pytest.mark.parametrize("tool", TOOLS[1:])
async def test_vault_reads_and_deletes_send_values_of_any_size(
        httpx_mock: HTTPXMock, test_env, mcp, tool):
    """Only tokenize values are limited in size."""
    httpx_mock.add_response(json=_ok({"field000": "", "field001": "y"}))
    fn = await get_tool(mcp, tool)
    await fn(**{_arg(tool): {"a": "", "b": "x" * 200}})
    assert len(httpx_mock.get_requests()) == 1
