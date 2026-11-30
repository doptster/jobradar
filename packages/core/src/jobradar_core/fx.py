"""Currency helpers shared by modules (normalizer, pipeline, API).

Rates are units per 1 USD, approximate. Override in config:
  modules: { normalizer: { impl: default, fx: { MYR: 4.3 } } }
"""

from __future__ import annotations

from .models import Country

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

COUNTRY_CURRENCY: dict[Country, str] = {Country.SG: "SGD", Country.MY: "MYR"}


def convert(
    amount: float | None, src: str, dst: str, fx: dict[str, float] | None = None
) -> float | None:
    if amount is None:
        return None
    if src == dst:
        return amount
    rates = fx or DEFAULT_FX
    if src not in rates or dst not in rates:
        raise KeyError(f"no FX rate for {src}->{dst}")
    return round(amount / rates[src] * rates[dst], 2)
