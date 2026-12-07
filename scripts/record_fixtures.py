#!/usr/bin/env python3
"""Re-record trimmed real API responses used by source tests (run when an API changes).

uv run --with httpx scripts/record_fixtures.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
ATS = ROOT / "packages/sources/sources-ats/tests/fixtures"
MCF = ROOT / "packages/sources/sources-mcf/tests/fixtures"
APAC = re.compile(r"singapore|malaysia|kuala lumpur", re.I)
c = httpx.Client(timeout=60, headers={"User-Agent": "jobradar-fixtures"})


def trim(s: Any, n: int = 1200) -> Any:
    return s[:n] if isinstance(s, str) else s


def pick(items: list[dict[str, Any]], loc: Any, k: int = 3) -> list[dict[str, Any]]:
    hits = [i for i in items if APAC.search(json.dumps(loc(i)))][:k]
    others = [i for i in items if i not in hits][:1]
    return hits + others


def save(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", path.relative_to(ROOT))


gh = c.get("https://boards-api.greenhouse.io/v1/boards/xendit/jobs?content=true").json()
jobs = pick(gh["jobs"], lambda j: j["location"])
for j in jobs:
    j["content"] = trim(j["content"])
save(ATS / "greenhouse_xendit.json", {"jobs": jobs, "meta": {"total": len(jobs)}})

lv = c.get("https://api.lever.co/v0/postings/ninjavan?mode=json").json()
sal = [j for j in lv if j.get("salaryRange")][:2]
jobs = sal + [j for j in pick(lv, lambda j: j["categories"]) if j not in sal][:2]
for j in jobs:
    for k in (
        "description",
        "descriptionPlain",
        "descriptionBody",
        "descriptionBodyPlain",
        "additional",
        "additionalPlain",
        "opening",
        "openingPlain",
    ):
        j[k] = trim(j.get(k, ""), 600)
    j["lists"] = [
        {"text": li["text"], "content": trim(li["content"], 400)} for li in j.get("lists", [])[:2]
    ]
save(ATS / "lever_ninjavan.json", jobs)

ab = c.get(
    "https://api.ashbyhq.com/posting-api/job-board/airwallex?includeCompensation=true"
).json()
jobs = pick(ab["jobs"], lambda j: [j["location"], j.get("secondaryLocations")])
for j in jobs:
    j["descriptionHtml"] = trim(j["descriptionHtml"])
    j["descriptionPlain"] = trim(j["descriptionPlain"])
save(ATS / "ashby_airwallex.json", {"apiVersion": ab.get("apiVersion"), "jobs": jobs})

mcf = c.get(
    "https://api.mycareersfuture.gov.sg/v2/jobs",
    params={"search": "staff engineer", "limit": 4, "page": 0},
).json()
for r in mcf["results"]:
    r["description"] = trim(r["description"])
    for co in ("postedCompany", "hiringCompany"):
        if r.get(co):
            r[co]["description"] = trim(r[co].get("description"), 200)
save(MCF / "mcf_staff_engineer.json", {"results": mcf["results"], "total": mcf["total"]})
