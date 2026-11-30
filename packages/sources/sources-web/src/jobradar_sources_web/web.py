"""`web_search` source: find postings that aren't on the ATS boards or MyCareersFuture.

Uses Claude with the server-side web search tool. Two safeguards:
- Grounding: a posting is kept only if its URL appeared in the search results Claude
  actually received. The model cannot invent postings or links.
- Budget: at most `max_queries` searches per crawl (each search costs roughly
  US$0.01 plus tokens), seed titles first.

    sources: { web_search: { enabled: true, max_queries: 6 } }   # needs ANTHROPIC_API_KEY
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlsplit

import anthropic
from jobradar_core.models import Country, RawJob, SearchQuery

DEFAULT_MODEL = "claude-opus-5-5"
COUNTRY = {Country.MY: ("Malaysia", "MY"), Country.SG: ("Singapore", "SG")}
SKIP_HOSTS = re.compile(
    r"(^|\.)(linkedin\.com|indeed\.com|glassdoor\.\w+|jobstreet\.com|"
    r"mycareersfuture\.gov\.sg|greenhouse\.io|lever\.co|ashbyhq\.com)$"
)

PROMPT = """Find currently open job postings for "{title}" in {place}, posted in the last
{days} days. Prefer company career pages and small job boards; skip LinkedIn, Indeed,
Glassdoor, JobStreet, MyCareersFuture, Greenhouse, Lever and Ashby (already covered).

Reply with only a JSON array (no prose), at most 10 items, each:
{{"title": str, "company": str, "location": str, "url": str, "snippet": str}}
Use the exact URL of the posting page from the search results. Return [] if none."""


def _norm_url(u: str) -> str:
    p = urlsplit(u.strip())
    return f"{p.netloc.lower().removeprefix('www.')}{p.path.rstrip('/')}"


def _json_array(text: str) -> list[dict[str, Any]]:
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        return []
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []


class WebSearchSource:
    name = "web_search"
    version = "0.1.0"
    supports_query = True

    def __init__(
        self,
        model: str | None = None,
        max_queries: int = 6,
        max_uses: int = 3,
        api_key_env: str = "ANTHROPIC_API_KEY",
        client: Any = None,
        **_: object,
    ) -> None:
        if client is None:
            if not os.environ.get(api_key_env):
                raise ValueError(f"web_search needs {api_key_env}")
            client = anthropic.Anthropic()
        self.client, self.model = client, model or DEFAULT_MODEL
        self.max_queries, self.max_uses = max_queries, max_uses
        self.used = 0

    def _ask(self, query: SearchQuery) -> tuple[str, set[str]]:
        place, code = COUNTRY[query.country]
        if query.city:
            place = f"{query.city}, {place}"
        messages: list[dict[str, Any]] = [
            {
                "role": "user",
                "content": PROMPT.format(
                    title=query.title, place=place, days=query.posted_within_days
                ),
            }
        ]
        tool = {
            "type": "web_search_20260209",
            "name": "web_search",
            "max_uses": self.max_uses,
            "user_location": {"type": "approximate", "country": code},
        }
        seen_urls: set[str] = set()
        text = ""
        for _ in range(3):  # server tools may pause a long turn; resume it
            resp = self.client.messages.create(
                model=self.model, max_tokens=8000, messages=messages, tools=[tool]
            )
            for block in resp.content:
                if block.type == "web_search_tool_result" and isinstance(block.content, list):
                    seen_urls |= {
                        _norm_url(r.url) for r in block.content if getattr(r, "url", None)
                    }
                elif block.type == "text":
                    text += block.text
            if resp.stop_reason != "pause_turn":
                break
            messages.append({"role": "assistant", "content": resp.content})
        return text, seen_urls

    def search(self, query: SearchQuery) -> Iterator[RawJob]:
        if query.country not in COUNTRY or self.used >= self.max_queries:
            return
        self.used += 1
        text, grounded = self._ask(query)
        for item in _json_array(text):
            url, title, company = (
                str(item.get(k) or "").strip() for k in ("url", "title", "company")
            )
            host = urlsplit(url).netloc.lower()
            if not (url.startswith("http") and title and company) or SKIP_HOSTS.search(host):
                continue
            if _norm_url(url) not in grounded:
                continue  # not in the search results: never trust a model-written URL
            yield RawJob(
                source=self.name,
                external_id=_norm_url(url)[:200],
                url=url,
                title=title,
                company=company,
                location=str(item.get("location") or "") or None,
                country_hint=query.country,
                description=str(item.get("snippet") or ""),
                payload={"query": query.title},
            )
