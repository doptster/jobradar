"""What employees say about a company: links to the review sites, and (with a Claude key) a
summary built with web search that keeps only links seen in the search results.

JobRadar doesn't scrape Glassdoor, Indeed or other review sites (their terms forbid it).
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote_plus

from pydantic import BaseModel, Field

from .generate import Source, _norm


class ReviewLink(BaseModel):
    site: str
    url: str


class Reviews(BaseModel):
    company: str
    found: bool  # False: the search found no employee reviews
    overall: str = ""  # 2-4 sentences: the general picture
    ratings: list[str] = Field(default_factory=list)  # "Glassdoor 3.9/5 (1,200 reviews)", as shown
    pros: list[str] = Field(default_factory=list)
    cons: list[str] = Field(default_factory=list)
    engineering: str = ""  # what engineers specifically say, if anything
    sources: list[Source] = Field(default_factory=list)


SITES = [
    ("Glassdoor", "glassdoor.com"),
    ("Indeed", "indeed.com"),
    ("JobStreet", "jobstreet.com"),
    ("Blind", "teamblind.com"),
    ("Reddit", "reddit.com"),
]


def review_links(company: str) -> list[ReviewLink]:
    """Search links for each review site (opened by you, in your browser)."""
    return [
        ReviewLink(
            site=name,
            url=f"https://www.google.com/search?q={quote_plus(f'site:{dom} {company} reviews')}",
        )
        for name, dom in SITES
    ]


PROMPT = """Find what current and former employees say about working at {company}{where}.
Search employee review sites (Glassdoor, Indeed company reviews, JobStreet company reviews,
Blind) and discussion threads (Reddit). Prefer recent reviews (last 2-3 years) and anything
specific to engineering or tech teams.

Reply with only JSON:
{{"found": bool, "overall": str (2-4 sentences, balanced), "ratings": [str, e.g. "Glassdoor
3.9/5 (1,200 reviews)", only ratings you saw on a page], "pros": [str x 3-5], "cons": [str x
3-5], "engineering": str (what engineers say; "" if nothing specific), "sources": [{{"title":
str, "url": str}}]}}
Only cite URLs that appeared in your search results. If you find no employee reviews, set
"found": false and leave the lists empty. Do not invent ratings."""


def summarise_reviews(company: str, client: Any, model: str, country: str | None = None) -> Reviews:
    """`client`: an anthropic.Anthropic. Uses the web search tool; ungrounded links dropped."""
    where = f" (in {country})" if country else ""
    tool = {"type": "web_search_20260209", "name": "web_search", "max_uses": 6}
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": PROMPT.format(company=company, where=where)}
    ]
    seen: set[str] = set()
    text = ""
    for _ in range(3):
        resp = client.messages.create(model=model, max_tokens=8000, messages=messages, tools=[tool])
        for b in resp.content:
            if b.type == "web_search_tool_result" and isinstance(b.content, list):
                seen |= {_norm(r.url) for r in b.content if getattr(r, "url", None)}
            elif b.type == "text":
                text += b.text
        if resp.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": resp.content})
    m = re.search(r"\{.*\}", text, re.S)
    data = json.loads(m.group(0)) if m else {}
    sources = [
        Source(**s)
        for s in data.get("sources", [])
        if isinstance(s, dict) and s.get("url") and _norm(s["url"]) in seen
    ]
    found = bool(data.get("found")) and bool(sources)  # no grounded source: don't trust it
    return Reviews(
        company=company,
        found=found,
        overall=data.get("overall", "") if found else "",
        ratings=[str(x) for x in data.get("ratings", [])] if found else [],
        pros=[str(x) for x in data.get("pros", [])] if found else [],
        cons=[str(x) for x in data.get("cons", [])] if found else [],
        engineering=data.get("engineering", "") if found else "",
        sources=sources,
    )
