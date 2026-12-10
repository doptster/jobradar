"""A small client for the JobRadar API, as the MCP tools need it.

The MCP server is a thin layer: everything goes through the same API the web app uses, so
there is one writer to the database and the same rules apply. Settings come from env:
`JOBRADAR_API_URL` (default http://127.0.0.1:8000) and `JOBRADAR_PASSWORD` when the API has one.
"""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import quote

import httpx

DEFAULT_URL = "http://127.0.0.1:8000"


class JobRadarError(Exception):
    """The API is down or refused the request; the message is safe to show Claude."""


class JobRadarClient:
    def __init__(
        self,
        base_url: str | None = None,
        password: str | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 30.0,
    ) -> None:
        url = base_url or os.environ.get("JOBRADAR_API_URL") or DEFAULT_URL
        pw = os.environ.get("JOBRADAR_PASSWORD", "") if password is None else password
        # Same header the web app sends: URL-encoded, so any character is safe.
        headers = {"X-JobRadar-Key": quote(pw, safe="")} if pw else {}
        self.base_url = url.rstrip("/")
        self.http = httpx.Client(
            base_url=self.base_url, headers=headers, timeout=timeout, transport=transport
        )

    def _send(self, method: str, path: str, **kw: Any) -> Any:
        try:
            r = self.http.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise JobRadarError(
                f"Can't reach the JobRadar API at {self.base_url}. Is JobRadar running "
                f"(start-jobradar.cmd)? ({type(e).__name__})"
            ) from e
        if r.status_code == 401:
            raise JobRadarError("The JobRadar API needs a password: set JOBRADAR_PASSWORD.")
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail", r.text)
            except ValueError:
                detail = r.text
            raise JobRadarError(f"JobRadar API {r.status_code}: {detail}")
        return r.json() if r.content else None

    def get(self, path: str, **params: Any) -> Any:
        clean = {k: v for k, v in params.items() if v is not None}
        return self._send("GET", path, params=clean)

    def post(self, path: str, body: dict[str, Any] | None = None, **params: Any) -> Any:
        clean = {k: v for k, v in params.items() if v is not None}
        return self._send("POST", path, json=body, params=clean)

    def get_or_none(self, path: str, **params: Any) -> Any:
        """Like `get`, but None when the API says it doesn't exist (404)."""
        try:
            return self.get(path, **params)
        except JobRadarError as e:
            if " 404:" in str(e):
                return None
            raise
