"""Polite HTTP client: identifies itself, rate-limits per host, retries 429/5xx."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

log = logging.getLogger(__name__)
USER_AGENT = "JobRadar/0.1 (+https://github.com/doptster/jobradar; personal job search)"


class PoliteClient:
    def __init__(
        self,
        min_interval: float = 0.5,
        retries: int = 3,
        timeout: float = 30,
        client: httpx.Client | None = None,
        backoff: float = 1.0,  # first retry waits `backoff` s, then doubles (Retry-After wins)
        max_backoff: float = 30,
    ) -> None:
        self.c = client or httpx.Client(
            timeout=timeout, headers={"User-Agent": USER_AGENT}, follow_redirects=True
        )
        self.min_interval, self.retries = min_interval, retries
        self.backoff, self.max_backoff = backoff, max_backoff
        self._last: dict[str, float] = {}

    def _send(self, method: str, url: str, **kw: Any) -> httpx.Response:
        host = httpx.URL(url).host
        for attempt in range(self.retries + 1):
            wait = self.min_interval - (time.monotonic() - self._last.get(host, 0))
            if wait > 0:
                time.sleep(wait)
            self._last[host] = time.monotonic()
            r = self.c.request(method, url, **kw)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < self.retries:
                delay = float(r.headers.get("Retry-After", self.backoff * 2**attempt))
                log.warning("%s -> %s, retrying in %.1fs", url, r.status_code, delay)
                time.sleep(min(delay, self.max_backoff))
                continue
            r.raise_for_status()
            return r
        raise RuntimeError("unreachable")

    def get_json(self, url: str, **params: Any) -> Any:
        return self._send("GET", url, params=params or None).json()

    def post_json(self, url: str, body: Any) -> Any:
        return self._send("POST", url, json=body, headers={"Accept": "application/json"}).json()

    def get_text(self, url: str) -> str:
        return self._send("GET", url).text
