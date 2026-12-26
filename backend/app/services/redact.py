"""Keep secrets and raw request URLs out of anything a user can read (job traces, API errors).

httpx and SDK exceptions embed the full request URL in their message, and some APIs take the key
as a query parameter (OpenWeather's `appid`), so `str(exc)` can carry a live key. Turn exceptions
into short, fixed descriptions, and scrub any free text that still has to be shown.
"""
import re

import httpx

_SECRET_PARAM = re.compile(r"(?i)\b(appid|api[_-]?key|key|token|access_token|secret|signature)=[^&\s'\"]+")
_BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]+")
_KEY_LIKE = re.compile(r"\b(gsk_|sk-|rzp_(?:live|test)_|AIza)[A-Za-z0-9_\-]{6,}")


def redact(text: str) -> str:
    """Mask secret-looking query parameters, bearer tokens and provider key prefixes."""
    text = _SECRET_PARAM.sub(lambda m: f"{m.group(1)}=[redacted]", str(text or ""))
    text = _BEARER.sub("Bearer [redacted]", text)
    return _KEY_LIKE.sub(lambda m: f"{m.group(1)}[redacted]", text)


def describe_error(exc: BaseException, service: str) -> str:
    """A user-safe one-liner for a failed outbound call: status code or error type, never the URL."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"{service} returned HTTP {exc.response.status_code}"
    if isinstance(exc, httpx.TimeoutException):
        return f"{service} timed out"
    if isinstance(exc, httpx.RequestError):
        return f"{service} unreachable ({type(exc).__name__})"
    return f"{service} failed ({type(exc).__name__})"
