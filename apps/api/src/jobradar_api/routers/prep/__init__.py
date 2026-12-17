"""Interview prep routes, one module per topic, all under /prep."""

from fastapi import APIRouter

from . import call, coding, company, design, generated, mock, plans

router = APIRouter(prefix="/prep", tags=["prep"])
for _m in (plans, generated, company, call, mock, design, coding):
    router.include_router(_m.router)

__all__ = ["router"]
