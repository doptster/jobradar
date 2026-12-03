"""Offers you've received, compared by what you keep (estimates; see jobradar_offers)."""

from __future__ import annotations

from fastapi import APIRouter
from jobradar_offers import Comparison, Offer, compare
from jobradar_storage import DocumentRepo
from pydantic import BaseModel

from ..deps import ConfigDep, SessionDep

router = APIRouter(prefix="/offers", tags=["offers"])
KIND = "offers"


class OffersOut(BaseModel):
    offers: list[Offer]
    comparison: Comparison


def _load(s: SessionDep) -> list[Offer]:
    return [Offer.model_validate(x) for x in (DocumentRepo(s).latest(KIND) or {}).get("items", [])]


@router.get("", response_model=OffersOut)
def list_offers(s: SessionDep, cfg: ConfigDep) -> OffersOut:
    items = _load(s)
    return OffersOut(offers=items, comparison=compare(items, cfg.search.salary.currency))


@router.put("", response_model=OffersOut)
def save_offers(body: list[Offer], s: SessionDep, cfg: ConfigDep) -> OffersOut:
    DocumentRepo(s).save(KIND, {"items": [o.model_dump() for o in body]})
    s.commit()
    return OffersOut(offers=body, comparison=compare(body, cfg.search.salary.currency))


@router.post("/preview", response_model=Comparison)
def preview(body: list[Offer], cfg: ConfigDep) -> Comparison:
    """Compare without saving (as you type)."""
    return compare(body, cfg.search.salary.currency)
