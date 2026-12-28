from fastmcp import FastMCP
from mcp.types import ToolAnnotations

from altr_mcp.settings import get_settings
from altr_mcp.utils import critical_tokenization
from altr_mcp.utils.logging import log_tool
from altr_mcp.utils.results import failure
from altr_mcp.utils.tokens import check_values, decoded_data, encode_values


def _delete_result(response, key_map: dict[str, str]) -> dict:
    """The delete outcome; raises naming the caller's keys that weren't deleted.

    The API answers 200 with `{"unprocessed": [...], "success": bool}`, each
    item `{"<field>": "<token>", "message", "statusCode"}`.
    """
    if not isinstance(response, dict) or "unprocessed" not in response:
        if failure(response) is not None:
            raise ValueError(f"Critical delete failed: {failure(response)}")
        raise ValueError("Critical delete returned an unexpected response.")
    unprocessed = response.get("unprocessed") or []
    if not unprocessed:
        return {"success": True, "data": response, "error": None}
    reasons = []
    for item in unprocessed:
        field = next((k for k in item if k not in ("message", "statusCode")), None)
        reasons.append(f"{key_map.get(field, field)} ({item.get('message')}, "
                       f"HTTP {item.get('statusCode')})")
    rest = "" if len(unprocessed) >= len(key_map) else "; the others were deleted"
    raise ValueError(
        f"Critical delete failed for {len(unprocessed)} of {len(key_map)} "
        f"tokens{rest}: {'; '.join(reasons)}")


def register(mcp: FastMCP) -> None:

    @mcp.tool()
    @log_tool
    async def critical_tokenize(
            values: dict[str, str],
            deterministic: bool = False
            ) -> dict:
        """Tokenize plaintext values using ALTR critical tokenization.

        Replaces plaintext strings with critical tokens
        (`token_` and 64 letters and digits, 70 characters). Tokens can be detokenized
        later. Deterministic tokenization produces the same token for the
        same input value.

        1 to 1024 values per call. Each value must be 1 to 128
        characters.

        Args:
            values: Dict mapping user-defined keys to plaintext strings
                to tokenize (e.g. {"ssn": "123-45-6789",
                "email": "user@example.com"}).
            deterministic: If True, the same plaintext always produces
                the same token, and a failed call is retried. Default False
                (random token each time): a failed call is not retried, since
                a repeat would mint a second set of tokens.
        """
        check_values(values, size="characters")
        settings = get_settings()
        encoded, key_map = encode_values(values)
        response = await critical_tokenization.tokenize(
            settings.auth, encoded, deterministic)
        data = decoded_data(response, key_map, "Critical tokenize")
        return {"success": True, "data": data, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def critical_detokenize(tokens: dict[str, str]) -> dict:
        """Detokenize critical tokens to recover plaintext values.

        Fails if any value in `tokens` is not a valid critical token
        (`token_` and 64 letters and digits, 70 characters). For mixed inputs (tokens
        and non-tokens), use `critical_partial_detokenize` instead.

        1 to 1024 values per call, each 1 to 128 characters. Tokens are
        case-sensitive.

        Args:
            tokens: Dict mapping user-defined keys to critical tokens
                (e.g. {"ssn": "token_abc123...",
                "email": "token_xyz456..."}).
        """
        check_values(tokens, size="characters")
        settings = get_settings()
        encoded, key_map = encode_values(tokens)
        response = await critical_tokenization.detokenize(
            settings.auth, encoded)
        data = decoded_data(response, key_map, "Critical detokenize")
        return {"success": True, "data": data, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def critical_partial_detokenize(values: dict[str, str]) -> dict:
        """Detokenize critical tokens, passing non-token values through unchanged.

        Unlike `critical_detokenize`, this does not fail when non-token
        values are present. Valid tokens are detokenized; all other values
        are returned as-is.

        1 to 1024 values per call, each 1 to 128 characters.

        Args:
            values: Dict mapping user-defined keys to critical tokens or
                plaintext strings. Non-token values are passed through
                (e.g. {"ssn": "token_abc123...",
                "name": "already-plaintext"}).
        """
        check_values(values, size="characters")
        settings = get_settings()
        encoded, key_map = encode_values(values)
        response = await critical_tokenization.partial_detokenize(
            settings.auth, encoded)
        data = decoded_data(response, key_map, "Critical partial detokenize")
        return {"success": True, "data": data, "error": None}

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=True))
    @log_tool
    async def critical_delete_tokens(tokens: dict[str, str]) -> dict:
        """Delete critical tokens, removing them from the token store.

        Invalid tokens are silently ignored (no failure). If a deleted
        deterministic token is re-tokenized with the same plaintext, a new
        token is generated. If some tokens can't be deleted, the call fails
        and names their keys; the others were deleted, and calling again
        with the named keys is safe.

        1 to 1024 values per call, each 1 to 128 characters.

        Args:
            tokens: Dict mapping user-defined keys to critical tokens to
                delete (e.g. {"ssn": "token_abc123...",
                "email": "token_xyz456..."}).
        """
        check_values(tokens, size="characters")
        settings = get_settings()
        encoded, key_map = encode_values(tokens)
        response = await critical_tokenization.delete_tokens(
            settings.auth, encoded)
        return _delete_result(response, key_map)
