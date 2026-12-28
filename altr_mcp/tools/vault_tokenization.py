from fastmcp import FastMCP
from mcp.types import ToolAnnotations

from altr_mcp.settings import get_settings
from altr_mcp.utils import vault_tokenization
from altr_mcp.utils.logging import log_tool
from altr_mcp.utils.tokens import check_values, decoded_data, encode_values


def register(mcp: FastMCP) -> None:

    @mcp.tool()
    @log_tool
    async def vault_tokenize(
            values: dict[str, str],
            deterministic: bool = False
            ) -> dict:
        """Tokenize plaintext values using ALTR vaulted tokenization.

        Replaces plaintext strings with vault tokens. Non-deterministic
        tokens use the prefix `vaultn_`; deterministic tokens use `vaultd_`.
        Either prefix is followed by 64 characters (71 in all).
        Tokens are stored in the ALTR vault and can be detokenized later.

        Rate-limited to 492 requests/month and 50 requests/second.
        1 to 1024 values per call. Each value must be 1 to 128 bytes in
        UTF-8.

        Args:
            values: Dict mapping user-defined keys to plaintext strings
                to tokenize (e.g. {"ssn": "123-45-6789",
                "email": "user@example.com"}).
            deterministic: If True, the same plaintext always produces
                the same token, and a failed call is retried. Default False
                (random token each time): a failed call is not retried, since
                a repeat would mint a second set of tokens.
        """
        check_values(values, size="bytes")
        settings = get_settings()
        encoded, key_map = encode_values(values)
        response = await vault_tokenization.tokenize(
            settings.auth, encoded, deterministic)
        data = decoded_data(response, key_map, "Vault tokenize")
        return {"success": True, "data": data, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def vault_detokenize(tokens: dict[str, str]) -> dict:
        """Detokenize vault tokens to recover plaintext values.

        Fails if any value in `tokens` is not a valid vault token
        (prefix `vaultd_` or `vaultn_`). For mixed inputs (tokens and
        non-tokens), use `vault_partial_detokenize` instead.

        Rate-limited to 492 requests/month and 50 requests/second.
        1 to 1024 values per call. Tokens are case-sensitive.

        Args:
            tokens: Dict mapping user-defined keys to vault tokens
                (e.g. {"ssn": "vaultn_abc123...",
                "email": "vaultn_xyz456..."}).
        """
        check_values(tokens)
        settings = get_settings()
        encoded, key_map = encode_values(tokens)
        response = await vault_tokenization.detokenize(settings.auth, encoded)
        data = decoded_data(response, key_map, "Vault detokenize")
        return {"success": True, "data": data, "error": None}

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    @log_tool
    async def vault_partial_detokenize(values: dict[str, str]) -> dict:
        """Detokenize vault tokens, passing non-token values through unchanged.

        Unlike `vault_detokenize`, this does not fail when non-token values
        are present. Valid tokens are detokenized; all other values are
        returned as-is.

        Rate-limited to 492 requests/month and 50 requests/second.
        1 to 1024 values per call.

        Args:
            values: Dict mapping user-defined keys to vault tokens or
                plaintext strings. Non-token values are passed through
                (e.g. {"ssn": "vaultn_abc123...",
                "name": "already-plaintext"}).
        """
        check_values(values)
        settings = get_settings()
        encoded, key_map = encode_values(values)
        response = await vault_tokenization.partial_detokenize(
            settings.auth, encoded)
        data = decoded_data(response, key_map, "Vault partial detokenize")
        return {"success": True, "data": data, "error": None}

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=True))
    @log_tool
    async def vault_delete_tokens(tokens: dict[str, str]) -> dict:
        """Permanently delete vault tokens from the ALTR vault.

        Deleted tokens cannot be detokenized. If a deleted deterministic
        token is re-tokenized with the same plaintext, a new token is
        generated.

        Rate-limited to 492 requests/month and 50 requests/second.
        1 to 1024 values per call.

        Args:
            tokens: Dict mapping user-defined keys to vault tokens to
                delete (e.g. {"ssn": "vaultn_abc123...",
                "email": "vaultn_xyz456..."}).
        """
        check_values(tokens)
        settings = get_settings()
        encoded, key_map = encode_values(tokens)
        response = await vault_tokenization.delete_tokens(settings.auth, encoded)
        data = decoded_data(response, key_map, "Vault delete")
        return {"success": True, "data": data, "error": None}
