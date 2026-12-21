"""Reading a failed api.request result."""
import json


def failure(response) -> str | None:
    """The upstream's reason when a call failed, else None.

    Error bodies carry the reason as `data.message` (tokenization) or
    `message` (key management).
    """
    if not isinstance(response, dict) or response.get("success") is not False:
        return None
    status = response.get("status_code")
    if "body" not in response:
        return str(response.get("message") or f"HTTP {status}")
    body = (response.get("body") or "").strip()
    try:
        parsed = json.loads(body)
        message = (parsed.get("data") or {}).get("message") or parsed.get("message")
    except (ValueError, AttributeError):
        message = None
    if isinstance(message, list):
        message = "; ".join(map(str, message))
    message = message or body[:200]
    return f"HTTP {status}" + (f": {message}" if message else "")
