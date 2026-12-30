"""Unit tests for altr_mcp.utils.results.failure."""
import pytest

from altr_mcp.utils.results import failure


@pytest.mark.parametrize("response, expected", [
    ({"success": True}, None),
    ({"data": {}}, None),
    ("text", None),
    ({"success": False, "status_code": 503, "message": "HTTP 503 (not retried)"},
     "HTTP 503 (not retried)"),
    ({"success": False, "status_code": 404}, "HTTP 404"),
    ({"success": False, "data": {"message": "Value too long"}}, "Value too long"),
    ({"success": False}, "the API reported a failure"),
    ({"success": False, "message": "Connection failed: timed out"},
     "Connection failed: timed out"),
    ({"success": False, "data": {"message": "inner"}, "message": "outer"}, "inner"),
    ({"success": False, "data": {"message": ["a", "b"]}}, "a; b"),
    ({"success": False, "status_code": 400, "body": '{"message": ["a", "b"]}'},
     "HTTP 400: a; b"),
    ({"success": False, "status_code": 400, "body": '{"data": {"message": "bad"}}'},
     "HTTP 400: bad"),
    ({"success": False, "status_code": 400, "body": '{"values": ["secret"]}'}, "HTTP 400"),
    ({"success": False, "status_code": 400, "body": '["x"]'}, "HTTP 400"),
    ({"success": False, "status_code": 400, "body": '"str"'}, "HTTP 400"),
    ({"success": False, "status_code": 502, "body": "<html>Bad Gateway</html>"},
     "HTTP 502: <html>Bad Gateway</html>"),
    ({"success": False, "status_code": 500, "body": ""}, "HTTP 500"),
])
def test_failure(response, expected):
    assert failure(response) == expected


@pytest.mark.parametrize("body,read_error,expected", [
    ('{"error": "limit is too big"}', True, "HTTP 400: limit is too big"),
    ('{"error": "limit is too big"}', False, "HTTP 400"),
    ('{"message": "in use", "error": "Conflict"}', True, "HTTP 400: in use"),
    ('{"error": {"value": "x"}}', True, "HTTP 400"),
])
def test_a_text_error_is_read_only_when_asked(body, read_error, expected):
    response = {"success": False, "status_code": 400, "body": body}
    assert failure(response, read_error=read_error) == expected
