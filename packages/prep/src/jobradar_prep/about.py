"""About a company: what it does, key facts and recent news.

Built on request with Claude's web search, once per company (every job there shares it).
Only links that came back in the search results are kept, and with none the summary is
dropped: an ungrounded company profile is worse than none.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from .generate import Source, grounded_sources, search_json


class About(BaseModel):
    company: str
    found: bool  # False: the search found nothing reliable about this company
    summary: str = ""  # what it does and how it makes money
    facts: list[str] = Field(default_factory=list)  # "Founded 2015", "HQ: Singapore"
    news: list[str] = Field(default_factory=list)  # last 12 months, one line each
    tech: str = ""  # stack / engineering blog, if public
    sources: list[Source] = Field(default_factory=list)


PROMPT = """Research the company {company}{where} for someone considering a job there.
Search for: what it does and its business model, founding year, headquarters, size
(employees), ownership or funding stage, notable customers or products, news from the last
12 months (funding, layoffs, acquisitions, launches, leadership changes), and its tech
stack or engineering blog.

Reply with only JSON:
{{"found": bool, "summary": str (60-120 words, plain and factual), "facts": [str, short
items like "Founded 2015", "HQ: Singapore", "About 1,200 employees", "Series D (2024)";
only facts you saw on a page], "news": [str, one line each with month and year, newest
first, at most 5], "tech": str ("" if nothing public), "sources": [{{"title": str, "url":
str}}]}}
Only cite URLs that appeared in your search results. If you can't tell which company this
is, or find nothing reliable, set "found": false and leave everything else empty."""


def about_company(company: str, client: Any, model: str, country: str | None = None) -> About:
    """`client`: an anthropic.Anthropic. Uses web search; ungrounded links are dropped."""
    where = f" (hiring in {country})" if country else ""
    data, seen = search_json(client, model, PROMPT.format(company=company, where=where), 6)
    sources = grounded_sources(data, seen)
    found = bool(data.get("found")) and bool(sources)
    if not found:
        return About(company=company, found=False)
    return About(
        company=company,
        found=True,
        summary=str(data.get("summary", "")),
        facts=[str(x) for x in data.get("facts", [])][:8],
        news=[str(x) for x in data.get("news", [])][:5],
        tech=str(data.get("tech", "")),
        sources=sources,
    )
