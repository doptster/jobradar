"""Salary parsing + currency conversion to a monthly figure."""

from __future__ import annotations

import re

from jobradar_core.models import SalaryPeriod

# Units per 1 USD. Approximate; override via config:
#   modules: { normalizer: { impl: default, fx: { MYR: 4.3 } } }
DEFAULT_FX: dict[str, float] = {
    "USD": 1.0,
    "SGD": 1.30,
    "MYR": 4.25,
    "EUR": 0.92,
    "GBP": 0.78,
    "AUD": 1.52,
    "CAD": 1.38,
    "NZD": 1.68,
    "HKD": 7.8,
    "JPY": 150.0,
    "CNY": 7.2,
    "TWD": 32.0,
    "KRW": 1380.0,
    "INR": 84.0,
    "IDR": 16000.0,
    "PHP": 58.0,
    "THB": 34.0,
    "VND": 25500.0,
    "AED": 3.67,
    "CHF": 0.88,
}

_SYMBOLS = [
    ("CA$", "CAD"),
    ("A$", "AUD"),
    ("S$", "SGD"),
    ("HK$", "HKD"),
    ("NZ$", "NZD"),
    ("US$", "USD"),
    ("RM", "MYR"),
    ("$", "USD"),
    ("€", "EUR"),
    ("£", "GBP"),
    ("¥", "JPY"),
    ("₹", "INR"),
]
_CODE = re.compile(r"\b(" + "|".join(DEFAULT_FX) + r")\b")
_NUM = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*([kKmM])?")


def detect_currency(text: str) -> str | None:
    m = _CODE.search(text.upper())
    if m:
        return m.group(1)
    for sym, code in _SYMBOLS:
        if sym in text:
            return code
    return None


def detect_period(text: str) -> SalaryPeriod | None:
    t = text.lower()
    if re.search(r"year|annual|annum|p\.?a\.?|/yr|\byr\b|1 year", t):
        return SalaryPeriod.ANNUAL
    if re.search(r"month|/mo\b|p\.?m\.?\b|monthly", t):
        return SalaryPeriod.MONTHLY
    return None


def parse_salary_text(
    text: str,
) -> tuple[float | None, float | None, str | None, SalaryPeriod | None]:
    """'CA$400K - CA$500K' -> (400000, 500000, 'CAD', None)."""
    nums: list[float] = []
    for raw, suffix in _NUM.findall(text):
        v = float(raw.replace(",", ""))
        if suffix in ("k", "K"):
            v *= 1_000
        elif suffix in ("m", "M"):
            v *= 1_000_000
        if v >= 100:  # ignore stray small numbers ("1 year", "2 days")
            nums.append(v)
    if not nums:
        return None, None, detect_currency(text), detect_period(text)
    lo, hi = min(nums[:2]), max(nums[:2])
    return lo, hi, detect_currency(text), detect_period(text)


def infer_period(
    lo: float | None, hi: float | None, currency: str, fx: dict[str, float]
) -> SalaryPeriod:
    """When unstated: >= ~USD 25k/period is almost certainly annual."""
    v = hi or lo or 0
    usd = v / fx.get(currency, 1.0)
    return SalaryPeriod.ANNUAL if usd >= 25_000 else SalaryPeriod.MONTHLY


def convert(amount: float | None, src: str, dst: str, fx: dict[str, float]) -> float | None:
    if amount is None:
        return None
    if src == dst:
        return amount
    if src not in fx or dst not in fx:
        raise KeyError(f"no FX rate for {src}->{dst}")
    return round(amount / fx[src] * fx[dst], 2)
