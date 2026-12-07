import json
from pathlib import Path

import httpx
import respx
from jobradar_core import registry
from jobradar_core.models import Country
from jobradar_sources_remote import RemoteBoardsSource, location_ok

FX = json.loads((Path(__file__).parent / "fixtures" / "remotive.json").read_text(encoding="utf-8"))


def test_location_filter() -> None:
    assert location_ok("Worldwide") and location_ok("APAC") and location_ok("UTC+8 ± 3h")
    assert location_ok("Malaysia only") and location_ok("Asia")
    assert not location_ok("USA Only") and not location_ok("Europe, UK")
    assert not location_ok("Worldwide (US residents only)") and not location_ok(None)


@respx.mock
def test_remotive_keeps_jobs_you_can_take_and_credits_remotive() -> None:
    route = respx.get("https://remotive.com/api/remote-jobs").mock(
        return_value=httpx.Response(200, json=FX)
    )
    src = RemoteBoardsSource(categories=["software-dev", "devops"], min_interval=0)
    jobs = list(src.search(None))
    assert route.call_count == 2  # one request per category, the same jobs deduped
    assert [j.title for j in jobs] == [
        "Staff Backend Engineer",
        "Engineering Manager",
        "Principal Engineer",
    ]
    j = jobs[0]
    assert j.url.startswith("https://remotive.com/") and j.payload["via"] == "Remotive"
    assert (
        "Via Remotive" in j.description and "Salary (as listed on Remotive): $140k" in j.description
    )
    assert "Build payment APIs in Go." in j.description and "<" not in j.description
    assert j.remote_hint and j.country_hint is Country.MY and j.location == "Remote (Worldwide)"
    assert j.external_id == "remotive:101" and j.posted_at and j.posted_at.day == 1


def test_registered_as_a_source() -> None:
    src = registry.create("sources", "remote_boards", country="sg")
    assert src.name == "remote_boards" and src.country is Country.SG
