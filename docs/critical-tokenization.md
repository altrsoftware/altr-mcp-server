# Critical Tokenization Tools (4 tools)

Tokenize and detokenize sensitive values using ALTR critical tokenization. Critical tokens are `token_` followed by 64 letters and digits (70 characters). Unlike vaulted tokenization, invalid tokens are silently ignored during deletion.

1 to 1024 values per call, each 1 to 128 characters. The tools refuse a call outside these limits before sending it, naming the key but not the value.

## Tool Summary

| Tool | Description |
|------|-------------|
| `critical_tokenize` | Tokenize plaintext values to critical tokens |
| `critical_detokenize` | Detokenize critical tokens to recover plaintext |
| `critical_partial_detokenize` | Detokenize tokens, passing non-tokens through unchanged |
| `critical_delete_tokens` | Delete critical tokens (invalid tokens silently ignored) |

## Workflow

All four tools accept a `dict[str, str]` where keys are user-defined identifiers (e.g. `"ssn"`, `"email"`) and values are the plaintext or token strings. The API uses positional field names (`field000`, `field001`, ...) internally; the tools translate automatically so responses are returned with the original keys.

1. Tokenize plaintext with `critical_tokenize` — returns a dict with the same keys mapped to critical tokens.
2. Detokenize later with `critical_detokenize` or `critical_partial_detokenize`.
3. Delete tokens with `critical_delete_tokens` when they are no longer needed. Invalid tokens are silently ignored.

## Token format comparison

| Service | Token format | Max values per call | Max value size |
|---------|-------------|---------------------|----------------|
| Vault | `vaultn_` / `vaultd_` and 64 characters (71) | 1024 | 1 to 128 bytes in UTF-8 (tokenize only) |
| Critical | `token_` and 64 letters and digits (70) | 1024 | 1 to 128 characters |

## Tool Details

### critical_tokenize

Tokenize plaintext values. Each value must be 1 to 128 characters. A random (non-deterministic) call is sent once and not retried on a 429 or 5xx, because a repeat would mint a second set of tokens; a deterministic call is retried.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `values` | dict[str, str] | yes | Keys are user-defined labels; values are plaintext strings to tokenize (e.g. `{"ssn": "123-45-6789"}`) |
| `deterministic` | bool | no | If `true`, the same plaintext always produces the same token. Default `false` |

---

### critical_detokenize

Detokenize critical tokens to recover plaintext. Fails if any value is not a valid critical token. Use `critical_partial_detokenize` for mixed inputs.

Tokens are case-sensitive.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `tokens` | dict[str, str] | yes | Keys are user-defined labels; values are critical tokens to detokenize (e.g. `{"ssn": "token_abc123..."}`) |

---

### critical_partial_detokenize

Detokenize critical tokens, passing non-token values through unchanged. Valid tokens are detokenized; all other values are returned as-is.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `values` | dict[str, str] | yes | Keys are user-defined labels; values are critical tokens or plaintext strings |

---

### critical_delete_tokens

Delete critical tokens. Invalid tokens are silently ignored (no failure). If a deleted deterministic token is re-tokenized with the same plaintext, a new token is generated. If some tokens can't be deleted, the call fails and names their keys; the others were deleted, and calling again with the named keys is safe.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `tokens` | dict[str, str] | yes | Keys are user-defined labels; values are critical tokens to delete |
