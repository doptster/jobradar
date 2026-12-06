from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from jobradar_core import __version__

from .auth import require_password
from .routers import (
    analytics,
    boards,
    career,
    companies,
    discover,
    documents,
    feedback,
    inbox,
    jobs,
    notify,
    offers,
    preferences,
    prep,
    salary,
    system,
    tracker,
    tuning,
)

# show JobRadar's own progress (e.g. "source mycareersfuture: 157 jobs in 40s") in the API log
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
for noisy in ("httpx", "httpcore"):
    logging.getLogger(noisy).setLevel(logging.WARNING)

app = FastAPI(title="JobRadar API", version=__version__)
app.middleware("http")(require_password)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(system.router)
app.include_router(jobs.router)
app.include_router(tracker.router)
app.include_router(documents.router)
app.include_router(analytics.router)
app.include_router(preferences.router)
app.include_router(inbox.router)
app.include_router(prep.router)
app.include_router(career.router)
app.include_router(tuning.router)
app.include_router(salary.router)
app.include_router(companies.router)
app.include_router(boards.router)
app.include_router(notify.router)
app.include_router(offers.router)
app.include_router(discover.router)
app.include_router(feedback.router)
