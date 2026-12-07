"""What you keep from an offer: gross, retirement contribution, social security, tax, costs.

Rules (rates, ceilings, reliefs, sources) are data in offers.yaml. Pure functions, no I/O;
the preview runs a JS port of the same logic.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any, Literal

import yaml
from jobradar_core.fx import DEFAULT_FX, convert
from pydantic import BaseModel, Field

Country = Literal["MY", "SG"]


class Offer(BaseModel):
    id: str
    label: str  # e.g. "Acme, Head of Engineering"
    application_id: str | None = None
    country: Country
    currency: str = ""  # empty = the country's currency
    base_monthly: float = Field(ge=0)
    months_per_year: float = Field(12, ge=1, le=24)  # 13 = a 13th month / AWS
    bonus_pct: float = Field(0, ge=0, le=500)  # target bonus, % of annual base
    equity_per_year: float = Field(0, ge=0)  # vesting value a year (taxed as income here)
    allowances_monthly: float = Field(0, ge=0)  # taxable fixed allowances
    on_ep: bool = False  # SG: on an Employment Pass (no CPF)
    no_retirement: bool = False  # MY: no EPF (e.g. some foreign workers)
    costs_monthly: float = Field(0, ge=0)  # rent and living costs you enter, same currency
    notes: str = ""


class Line(BaseModel):
    label: str
    year: float  # in the offer's currency


class TakeHome(BaseModel):
    offer_id: str
    currency: str
    gross: float
    retirement: float  # employee EPF / CPF
    social: float
    tax: float
    net: float  # after retirement, social and tax
    costs: float
    left: float  # net minus your costs
    lines: list[Line]
    notes: list[str]
    effective_tax_rate: float


@cache
def rules() -> dict[str, Any]:
    return dict(yaml.safe_load((Path(__file__).parent / "offers.yaml").read_text(encoding="utf-8")))


def tax_on(chargeable: float, brackets: list[list[Any]]) -> float:
    """Progressive tax on chargeable income; brackets are [upper bound or None, rate]."""
    tax, lower = 0.0, 0.0
    for upper, rate in brackets:
        top = chargeable if upper is None else min(chargeable, float(upper))
        if top > lower:
            tax += (top - lower) * float(rate)
        if upper is None or chargeable <= float(upper):
            break
        lower = float(upper)
    return tax


def take_home(o: Offer) -> TakeHome:
    r = rules()[o.country]
    cur = o.currency or r["currency"]
    notes: list[str] = []
    # convert to the country's currency for the rules, and back for the result
    # an unrounded rate (convert() rounds to cents, too coarse for a rate)
    k = 1.0 if cur == r["currency"] else DEFAULT_FX[r["currency"]] / DEFAULT_FX[cur]
    base_m = o.base_monthly * k
    ow_year = (base_m + o.allowances_monthly * k) * 12  # ordinary (monthly) wages
    extra_months = base_m * (o.months_per_year - 12)
    bonus = base_m * 12 * o.bonus_pct / 100
    aw_year = extra_months + bonus  # additional wages: 13th month, bonus
    equity = o.equity_per_year * k
    gross = ow_year + aw_year + equity

    # retirement (employee share)
    ret = r["retirement"]
    retirement = 0.0
    if o.country == "SG" and o.on_ep and ret.get("skip_on_ep"):
        notes.append("No CPF on an Employment Pass: higher take-home, but nothing saved for you.")
    elif o.country == "MY" and o.no_retirement:
        notes.append("No EPF on this offer.")
    else:
        cap_m = ret.get("monthly_ceiling")
        ow_cpf = min(ow_year / 12, float(cap_m)) * 12 if cap_m else ow_year
        if ret.get("annual_ceiling"):
            aw_cpf = max(0.0, min(aw_year, float(ret["annual_ceiling"]) - ow_cpf))
        else:
            aw_cpf = aw_year
        retirement = (ow_cpf + aw_cpf) * float(ret["employee"])
        if cap_m and ow_year / 12 > float(cap_m):
            notes.append(
                f"{ret['name']} stops at {r['currency']} {float(cap_m):,.0f} a month of salary."
            )

    social = sum(
        min(ow_year / 12, float(x["monthly_ceiling"])) * 12 * float(x["rate"]) for x in r["social"]
    )

    rel = r["reliefs"]
    ret_relief = (
        retirement if rel.get("retirement_max") is None else min(retirement, rel["retirement_max"])
    )
    chargeable = max(0.0, gross - float(rel["personal"]) - ret_relief)
    tax = tax_on(chargeable, r["brackets"])
    if r.get("rebate") and chargeable <= float(r["rebate"]["max_chargeable"]):
        tax = max(0.0, tax - float(r["rebate"]["amount"]))
    if equity:
        notes.append("Equity is counted at its yearly vesting value and taxed as income.")

    net = gross - retirement - social - tax
    costs = o.costs_monthly * k * 12
    back = 1 / k

    def c(x: float) -> float:
        return round(x * back, 2)

    lines = [Line(label="Base salary", year=c(base_m * 12))]
    if o.allowances_monthly:
        lines.append(Line(label="Allowances", year=c(o.allowances_monthly * k * 12)))
    if extra_months:
        lines.append(Line(label=f"Extra months ({o.months_per_year - 12:g})", year=c(extra_months)))
    if bonus:
        lines.append(Line(label=f"Target bonus ({o.bonus_pct:g}%)", year=c(bonus)))
    if equity:
        lines.append(Line(label="Equity (yearly vesting)", year=c(equity)))
    if retirement:
        lines.append(Line(label=f"{ret['name']} (your share)", year=-c(retirement)))
    for x in r["social"]:
        amt = min(ow_year / 12, float(x["monthly_ceiling"])) * 12 * float(x["rate"])
        lines.append(Line(label=x["name"], year=-c(amt)))
    lines.append(Line(label="Income tax (estimate)", year=-c(tax)))
    if costs:
        lines.append(Line(label="Your costs", year=-c(costs)))
    return TakeHome(
        offer_id=o.id,
        currency=cur,
        gross=c(gross),
        retirement=c(retirement),
        social=c(social),
        tax=c(tax),
        net=c(net),
        costs=c(costs),
        left=c(net - costs),
        lines=lines,
        notes=notes,
        effective_tax_rate=round(tax / gross, 4) if gross else 0.0,
    )


class Row(BaseModel):
    offer: Offer
    result: TakeHome  # in the offer's currency
    gross: float  # in your currency
    net: float
    left: float
    net_monthly: float
    left_monthly: float


class Comparison(BaseModel):
    currency: str  # yours
    rows: list[Row]
    notes: list[str]  # e.g. "Acme is 1.6x the gross of Beta but 1.3x what's left"
    sources: dict[str, list[dict[str, str]]]
    years: dict[str, str]


def compare(offers: list[Offer], currency: str) -> Comparison:
    rows: list[Row] = []
    for o in offers:
        t = take_home(o)

        def mine(x: float, t: TakeHome = t) -> float:
            return round(convert(x, t.currency, currency) or 0.0, 2)

        rows.append(
            Row(
                offer=o,
                result=t,
                gross=mine(t.gross),
                net=mine(t.net),
                left=mine(t.left),
                net_monthly=round(mine(t.net) / 12, 2),
                left_monthly=round(mine(t.left) / 12, 2),
            )
        )
    notes: list[str] = []
    if len(rows) >= 2:
        top = max(rows, key=lambda x: x.gross)
        for x in rows:
            if x is top or x.gross <= 0 or x.left <= 0:
                continue
            g, lft = top.gross / x.gross, top.left / x.left
            if abs(g - lft) >= 0.1:
                notes.append(
                    f"{top.offer.label} pays {g:.1f}\u00d7 the gross of {x.offer.label}, "
                    f"but leaves you {lft:.1f}\u00d7 as much after tax"
                    + (" and your costs." if top.result.costs or x.result.costs else ".")
                )
        best = max(rows, key=lambda x: x.left)
        if best is not top:
            notes.append(f"Most left over: {best.offer.label}.")
    used = {o.country for o in offers}
    r = rules()
    return Comparison(
        currency=currency,
        rows=rows,
        notes=notes,
        sources={c: r[c]["sources"] for c in sorted(used)},
        years={c: r[c]["year"] for c in sorted(used)},
    )
