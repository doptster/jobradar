"""DefaultNormalizer: implements `jobradar_core.contracts.Normalizer`."""

from __future__ import annotations

import html
import re
from datetime import UTC, datetime

from jobradar_core.models import (
    Confidence,
    Country,
    Job,
    RawJob,
    SalaryPeriod,
    SalaryRange,
    SalarySource,
    WorkMode,
)

from .salary import DEFAULT_FX, convert, infer_period, parse_salary_text

# city -> country. Longest names first so "Kuala Lumpur" beats "KL".
CITIES: dict[str, Country] = {
    "singapore": Country.SG,
    "kuala lumpur": Country.MY,
    "petaling jaya": Country.MY,
    "cyberjaya": Country.MY,
    "shah alam": Country.MY,
    "subang jaya": Country.MY,
    "putrajaya": Country.MY,
    "penang": Country.MY,
    "george town": Country.MY,
    "johor bahru": Country.MY,
    "bangsar": Country.MY,
    "mont kiara": Country.MY,
    "selangor": Country.MY,
    "ipoh": Country.MY,
    "kota kinabalu": Country.MY,
    "kuching": Country.MY,
    "melaka": Country.MY,
    "malacca": Country.MY,
    # Areas job boards name instead of the city (LinkedIn: "Mid Valley City (Hybrid)").
    # A longer name sits before any shorter one inside it ("kota damansara", "damansara").
    # Names shared with places abroad (Woodlands, Queenstown, Orchard) are left out.
    "klang valley": Country.MY,
    "mid valley": Country.MY,
    "kota damansara": Country.MY,
    "bandar utama": Country.MY,
    "damansara": Country.MY,
    "bukit jalil": Country.MY,
    "seri kembangan": Country.MY,
    "sri kembangan": Country.MY,
    "taman wilayah": Country.MY,
    "wilayah persekutuan": Country.MY,
    "puchong": Country.MY,
    "cheras": Country.MY,
    "ampang": Country.MY,
    "kajang": Country.MY,
    "bangi": Country.MY,
    "sepang": Country.MY,
    "sunway": Country.MY,
    "setia alam": Country.MY,
    "glenmarie": Country.MY,
    "klang": Country.MY,
    "rawang": Country.MY,
    "seremban": Country.MY,
    "nilai": Country.MY,
    "bayan lepas": Country.MY,
    "batu kawan": Country.MY,
    "iskandar puteri": Country.MY,
    "nusajaya": Country.MY,
    "johor": Country.MY,
    "changi": Country.SG,
    "jurong": Country.SG,
    "tampines": Country.SG,
    "bedok": Country.SG,
    "one-north": Country.SG,
    "one north": Country.SG,
    "buona vista": Country.SG,
    "raffles place": Country.SG,
    "marina bay": Country.SG,
    "tanjong pagar": Country.SG,
    "paya lebar": Country.SG,
    "pasir panjang": Country.SG,
    "kallang": Country.SG,
    "toa payoh": Country.SG,
    "ang mo kio": Country.SG,
    "bishan": Country.SG,
    "punggol": Country.SG,
    "seletar": Country.SG,
    "tuas": Country.SG,
}
# Regions and states, not cities: the country is enough.
_CITY_DISPLAY = {
    "selangor": None,
    "johor": None,
    "klang valley": None,
    "wilayah persekutuan": None,
}
_CITY_RX = {city: re.compile(rf"\b{re.escape(city)}\b") for city in CITIES}
_COUNTRY_WORDS = {
    Country.SG: re.compile(r"(?i:\bsingapore\b)|\bSG\b"),
    Country.MY: re.compile(r"(?i:\bmalaysia\b)|\bKL\b|\bMY\b"),
}
_TAG = re.compile(r"<[^>]+>")
_BLOCK = re.compile(r"</?(p|div|br|li|ul|ol|h[1-6]|tr)[^>]*>", re.IGNORECASE)
_WS = re.compile(r"[ \t\r\f\v]+")
_NL = re.compile(r"\n\s*\n+")


def html_to_text(s: str, limit: int = 20_000) -> str:
    s = html.unescape(html.unescape(s))  # greenhouse double-escapes
    s = _BLOCK.sub("\n", s)
    s = _TAG.sub("", s)
    s = _WS.sub(" ", s)
    s = _NL.sub("\n\n", s)
    return s.strip()[:limit]


def _valid_through(v: object) -> datetime | None:
    """The ad's closing date from a source payload (ISO text), if it gave one."""
    if not isinstance(v, str) or not v:
        return None
    try:
        d = datetime.fromisoformat(v)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


class DefaultNormalizer:
    name = "default"
    version = "0.1.0"

    def __init__(
        self, currency: str = "MYR", fx: dict[str, float] | None = None, **_: object
    ) -> None:
        self.currency = currency.upper()
        self.fx = {**DEFAULT_FX, **{k.upper(): v for k, v in (fx or {}).items()}}

    # -- location ----------------------------------------------------------------
    def location(self, raw: RawJob) -> tuple[Country, str | None]:
        loc = (raw.location or "").lower()
        for city, country in CITIES.items():
            if _CITY_RX[city].search(loc):
                display = _CITY_DISPLAY.get(city, city.title())
                if city == "singapore":
                    display = None  # city-state; country is enough
                return country, display
        for country, rx in _COUNTRY_WORDS.items():
            if rx.search(raw.location or ""):
                return country, None
        return raw.country_hint or Country.OTHER, None

    @staticmethod
    def work_mode(raw: RawJob) -> WorkMode:
        text = f"{raw.location or ''} {raw.title} {raw.payload.get('workplaceType', '')}".lower()
        if raw.remote_hint or "remote" in text:
            return WorkMode.REMOTE
        if "hybrid" in text:
            return WorkMode.HYBRID
        if "onsite" in text or "on-site" in text or "office" in text:
            return WorkMode.ONSITE
        return WorkMode.UNKNOWN

    # -- salary ------------------------------------------------------------------
    def salary(self, raw: RawJob) -> SalaryRange | None:
        lo, hi = raw.salary_min, raw.salary_max
        cur, period = raw.salary_currency, raw.salary_period
        if lo is None and hi is None and raw.salary_text:
            lo, hi, cur2, p2 = parse_salary_text(raw.salary_text)
            cur, period = cur or cur2, period or p2
        if lo is None and hi is None:
            return None
        cur = (cur or self.currency).upper()
        if cur not in self.fx:
            return None
        period = period or infer_period(lo, hi, cur, self.fx)
        rng = SalaryRange(
            currency=self.currency,
            min=convert(lo, cur, self.currency, self.fx),
            max=convert(hi, cur, self.currency, self.fx),
            period=period,
            source=SalarySource.LISTED,
            confidence=Confidence.HIGH if cur == self.currency else Confidence.MEDIUM,
            local_currency=cur,
            local_min=lo,
            local_max=hi,
        )
        return rng.monthly() if period is SalaryPeriod.ANNUAL else rng

    def normalize(self, raw: RawJob) -> Job:
        country, city = self.location(raw)
        return Job(
            title=re.sub(r"\s+", " ", raw.title).strip(),
            company=raw.company.strip(),
            url=raw.url,
            country=country,
            city=city,
            location=raw.location,
            work_mode=self.work_mode(raw),
            description=html_to_text(raw.description),
            employment_type=raw.employment_type,
            salary=self.salary(raw),
            sources=[f"{raw.source}:{raw.external_id}"],
            posted_at=raw.posted_at,
            valid_through=_valid_through(raw.payload.get("valid_through")),
        )
