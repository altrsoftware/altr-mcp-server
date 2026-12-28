"""Unit tests for tokenization tool helpers.

Tests encode_values and decode_response from altr_mcp.utils.tokens, which
the vault and critical tokenization tools share.
"""
import pytest

from altr_mcp.utils.tokens import check_values, decode_response, encode_values


# ── encode_values ────────────────────────────────────────────────────────────

def test_encode_values_single():
    encoded, key_map = encode_values({"ssn": "123-45-6789"})
    assert encoded == {"field000": "123-45-6789"}
    assert key_map == {"field000": "ssn"}


def test_encode_values_multiple():
    encoded, key_map = encode_values({
        "ssn": "123-45-6789",
        "email": "user@example.com",
        "name": "Alice",
    })
    assert encoded == {
        "field000": "123-45-6789",
        "field001": "user@example.com",
        "field002": "Alice",
    }
    assert key_map == {
        "field000": "ssn",
        "field001": "email",
        "field002": "name",
    }


def test_encode_values_preserves_order():
    keys = [f"k{i}" for i in range(15)]
    values = {k: f"v{i}" for i, k in enumerate(keys)}
    encoded, key_map = encode_values(values)
    for i, k in enumerate(keys):
        field = f"field{i:03d}"
        assert encoded[field] == f"v{i}"
        assert key_map[field] == k


def test_encode_values_empty():
    encoded, key_map = encode_values({})
    assert encoded == {}
    assert key_map == {}


# ── decode_response ──────────────────────────────────────────────────────────

def test_decode_response_single():
    key_map = {"field000": "ssn"}
    result = decode_response({"field000": "token_abc"}, key_map)
    assert result == {"ssn": "token_abc"}


def test_decode_response_multiple():
    key_map = {"field000": "ssn", "field001": "email"}
    api_resp = {"field000": "token_abc", "field001": "token_xyz"}
    result = decode_response(api_resp, key_map)
    assert result == {"ssn": "token_abc", "email": "token_xyz"}


def test_decode_response_unknown_keys_pass_through():
    key_map = {"field000": "ssn"}
    api_resp = {"field000": "token_abc", "error_message": "partial failure"}
    result = decode_response(api_resp, key_map)
    assert result["ssn"] == "token_abc"
    assert result["error_message"] == "partial failure"


def test_encode_then_decode_roundtrip():
    original = {"ssn": "tok1", "email": "tok2", "phone": "tok3"}
    encoded, key_map = encode_values(original)
    decoded = decode_response(encoded, key_map)
    assert decoded == original


# ── check_values ─────────────────────────────────────────────────────────────

def test_check_values_accepts_the_limits():
    check_values({f"k{i}": "x" for i in range(1024)})
    check_values({"a": "x" * 128}, size="bytes")
    check_values({"a": "é" * 128}, size="characters")
    check_values({"a": ""})


@pytest.mark.parametrize("size", [None, "bytes", "characters"])
def test_check_values_refuses_a_lone_surrogate_without_quoting_it(size):
    with pytest.raises(ValueError) as error:
        check_values({"ssn": "ab\ud800"}, size=size)
    assert str(error.value) == "The value for 'ssn' is not valid Unicode."


@pytest.mark.parametrize("values, size, message", [
    ({}, None, "Pass 1 to 1024 values a call; got 0."),
    ({f"k{i}": "x" for i in range(1025)}, None, "Pass 1 to 1024 values a call; got 1025."),
    ({"ssn": ""}, "characters", "The value for 'ssn' is empty."),
    ({"ssn": "x" * 129}, "bytes", "The value for 'ssn' is 129 bytes; the limit is 128."),
    ({"ssn": "é" * 65}, "bytes", "The value for 'ssn' is 130 bytes; the limit is 128."),
    ({"ssn": "é" * 129}, "characters",
     "The value for 'ssn' is 129 characters; the limit is 128."),
])
def test_check_values_refuses(values, size, message):
    with pytest.raises(ValueError) as error:
        check_values(values, size=size)
    assert str(error.value) == message
