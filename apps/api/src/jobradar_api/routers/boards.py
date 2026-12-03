"""Boards found for companies whose jobs reached you by email or that you added."""

from __future__ import annotations

import logging
import threading

from fastapi import APIRouter, BackgroundTasks, HTTPException
from jobradar_orchestrator import BoardSuggestion, dismiss_board, suggest_boards
from jobradar_orchestrator.boards import suggestions
from jobradar_storage import load_effective_config

from ..deps import ConfigDep, SessionDep, get_config, session_factory

log = logging.getLogger(__name__)
router = APIRouter(prefix="/boards/suggestions", tags=["boards"])
_busy = threading.Lock()


def refresh_boards() -> None:
    """Check new companies for a board (background; one run at a time; never raises)."""
    if not _busy.acquire(blocking=False):
        return
    try:
        with session_factory()() as s:
            found = suggest_boards(load_effective_config(s, get_config()), s)
        log.info("board suggestions: %d", len(found))
    except Exception:
        log.exception("board check failed")
    finally:
        _busy.release()


@router.get("", response_model=list[BoardSuggestion])
def list_suggestions(s: SessionDep, cfg: ConfigDep) -> list[BoardSuggestion]:
    return suggestions(cfg, s)


@router.post("/refresh", status_code=202)
def refresh(bg: BackgroundTasks) -> dict[str, str]:
    bg.add_task(refresh_boards)
    return {"status": "checking"}


@router.post("/{key:path}/dismiss", status_code=204)
def dismiss(key: str, s: SessionDep) -> None:
    if not dismiss_board(s, key):
        raise HTTPException(404, "no such suggestion")
