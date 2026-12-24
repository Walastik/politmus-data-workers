"""Keep API keys out of request URLs and error messages.

Ingest output lands in public CI logs, so the API clients send keys in
headers and pass any error they print or raise through these helpers.
"""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests

KEY_PARAMS = frozenset({"api_key", "apikey"})
_KEY_IN_TEXT = re.compile(r"((?:api_key|apikey)=)[^&\s'\"]*", re.IGNORECASE)


def redact(text):
    """Text with every api_key= / apikey= value replaced."""
    return _KEY_IN_TEXT.sub(r"\1REDACTED", str(text))


def strip_key_params(url):
    """URL without api_key / apikey query params (e.g. on a pagination link)."""
    parts = urlsplit(url)
    if not parts.query:
        return url
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    kept = [(name, value) for name, value in pairs if name.lower() not in KEY_PARAMS]
    if len(kept) == len(pairs):
        return url
    return urlunsplit(parts._replace(query=urlencode(kept)))


def safe_request_error(exc):
    """A copy of a requests error whose message cannot carry a key.

    Keeps the type and `.response` (callers read `response.status_code`) but
    drops the chained causes, which a traceback would otherwise print with
    their own unredacted messages. Raise it with `from None`.
    """
    message = redact(exc)
    response = getattr(exc, "response", None)
    try:
        safe = type(exc)(message, response=response)
    except TypeError:
        safe = requests.RequestException(message, response=response)
    safe.__cause__ = None
    safe.__context__ = None
    safe.__suppress_context__ = True
    return safe
