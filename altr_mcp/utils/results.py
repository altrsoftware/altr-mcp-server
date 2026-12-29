"""Reading a failed api.request result."""
import json


def _text(message):
    return "; ".join(map(str, message)) if isinstance(message, list) else message


def failure(response, read_error: bool = False) -> str | None:
    """The upstream's reason when a call failed, else None.

    Error bodies carry the reason as `data.message` (tokenization) or
    `message` (key management); a list of messages is joined with "; ".
    read_error=True also reads a text `error`, where the audit APIs put it.
    """
    if not isinstance(response, dict) or response.get("success") is not False:
        return None
    status = response.get("status_code")
    if "body" not in response:
        # A 2xx body with success false, or api.request's own failure.
        data = response.get("data")
        message = (data.get("message") if isinstance(data, dict) else None) \
            or response.get("message")
        message = _text(message)
        if status is None:
            return str(message or "the API reported a failure")
        return str(message or f"HTTP {status}")
    body = (response.get("body") or "").strip()
    try:
        parsed = json.loads(body)
    except ValueError:
        # Not JSON, such as a gateway's HTML page.
        message = body[:200]
    else:
        # A JSON body without a message isn't quoted: it may echo request values.
        try:
            message = (parsed.get("data") or {}).get("message") or parsed.get("message")
            if read_error and not message and isinstance(parsed.get("error"), str):
                message = parsed["error"]
        except AttributeError:
            message = None
    message = _text(message)
    return f"HTTP {status}" + (f": {message}" if message else "")
