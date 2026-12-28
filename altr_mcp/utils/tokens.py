"""Helpers shared by the vault and critical tokenization tools."""
from typing import Literal

from altr_mcp.utils.results import failure

# Both APIs take 1 to 1024 values a call and refuse the whole batch otherwise.
MAX_VALUES = 1024
MAX_VALUE_SIZE = 128


def check_values(values: dict[str, str], *,
                 size: Literal["bytes", "characters"] | None = None) -> None:
    """Refuse a batch the API would reject, naming keys but never values.

    Always checks there are 1 to MAX_VALUES values and each is valid Unicode.
    size: "bytes" (vault: UTF-8 bytes) or "characters" (critical) also checks
    each value is 1 to MAX_VALUE_SIZE long; None skips the size check.
    """
    if not 1 <= len(values) <= MAX_VALUES:
        raise ValueError(
            f"Pass 1 to {MAX_VALUES} values a call; got {len(values)}.")
    for key, value in values.items():
        try:
            encoded = value.encode("utf-8")
        except UnicodeEncodeError:
            # The request body couldn't be encoded either, and that error
            # quotes the character.
            raise ValueError(f"The value for {key!r} is not valid Unicode.") from None
        if size is None:
            continue
        length = len(encoded) if size == "bytes" else len(value)
        if length == 0:
            raise ValueError(f"The value for {key!r} is empty.")
        if length > MAX_VALUE_SIZE:
            raise ValueError(
                f"The value for {key!r} is {length} {size}; the limit is "
                f"{MAX_VALUE_SIZE}.")


def encode_values(values: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    """Translate user-supplied key names to field000..fieldNNN for the API.

    Returns:
        encoded: API-ready dict with field000... keys.
        key_map: Mapping from field000... back to original keys.
    """
    keys = list(values.keys())
    encoded = {
        f"field{i:03d}": values[k] for i, k in enumerate(keys)
    }
    key_map = {
        f"field{i:03d}": k for i, k in enumerate(keys)
    }
    return encoded, key_map


def decode_response(response: dict, key_map: dict[str, str]) -> dict:
    """Translate API field000... keys back to original user-supplied keys."""
    return {
        key_map.get(field_key, field_key): val
        for field_key, val in response.items()
    }


def decoded_data(response, key_map: dict[str, str], action: str) -> dict:
    """The response's data under the caller's keys; raises when the call failed."""
    reason = failure(response)
    if reason is not None:
        raise ValueError(f"{action} failed: {reason}")
    if (not isinstance(response, dict) or response.get("success") is not True
            or not isinstance(response.get("data"), dict)):
        raise ValueError(f"{action} returned an unexpected response.")
    return decode_response(response["data"], key_map)
