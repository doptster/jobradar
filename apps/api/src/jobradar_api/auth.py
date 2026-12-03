"""Optional single-user password.

With `JOBRADAR_PASSWORD` unset (the default, fine on your own PC), the API is open. Set it
before exposing JobRadar beyond your machine: every request then needs the same secret,
either in the `X-JobRadar-Key` header, URL-encoded (the web app sends it from its server,
never from the browser), or as HTTP Basic auth with any user name (handy for /docs).
/health stays open so Docker and uptime checks work.
"""

from __future__ import annotations

import base64
import hmac
import os
from collections.abc import Awaitable, Callable
from urllib.parse import unquote

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

HEADER = "x-jobradar-key"
OPEN_PATHS = {"/health"}


def _password() -> str:
    return os.environ.get("JOBRADAR_PASSWORD", "")


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def _basic_password(value: str) -> str | None:
    scheme, _, token = value.partition(" ")
    if scheme.lower() != "basic" or not token:
        return None
    try:
        decoded = base64.b64decode(token, validate=True).decode()
    except (ValueError, UnicodeDecodeError):
        return None
    return decoded.partition(":")[2]


def _key_matches(key: str, password: str) -> bool:
    """Headers arrive Latin-1 decoded. The web app sends the password URL-encoded (safe for
    any character); a raw UTF-8 value (e.g. from curl) is accepted too."""
    raw = key.encode("latin-1", errors="replace").decode("utf-8", errors="replace")
    return any(_same(k, password) for k in (unquote(key), key, raw))


def authorized(request: Request, password: str) -> bool:
    key = request.headers.get(HEADER)
    if key is not None:
        return _key_matches(key, password)
    basic = _basic_password(request.headers.get("authorization", ""))
    return basic is not None and _same(basic, password)


async def require_password(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    password = _password()
    if (
        not password
        or request.method == "OPTIONS"
        or request.url.path in OPEN_PATHS
        or authorized(request, password)
    ):
        return await call_next(request)
    return JSONResponse(
        {"detail": "JobRadar password required"},
        status_code=401,
        headers={"WWW-Authenticate": 'Basic realm="JobRadar"'},
    )
