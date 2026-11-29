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
    ) -> None:
        self.c = client or httpx.Client(
            timeout=timeout, headers={"User-Agent": USER_AGENT}, follow_redirects=True
        )
        self.min_interval, self.retries = min_interval, retries
        self._last: dict[str, float] = {}

    def get_json(self, url: str, **params: Any) -> Any:
        host = httpx.URL(url).host
        for attempt in range(self.retries + 1):
            wait = self.min_interval - (time.monotonic() - self._last.get(host, 0))
            if wait > 0:
                time.sleep(wait)
            self._last[host] = time.monotonic()
            r = self.c.get(url, params=params or None)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < self.retries:
                delay = float(r.headers.get("Retry-After", 2**attempt))
                log.warning("%s -> %s, retrying in %.1fs", url, r.status_code, delay)
                time.sleep(min(delay, 30))
                continue
            r.raise_for_status()
            return r.json()
        raise RuntimeError("unreachable")
