"""Deterministic prep plans: a dated plan before an interview, and a weekly routine.

The plan front-loads fundamentals, spreads categories by the role's band (more system
design and leadership for staff/management roles), and keeps the last two days for a
mock interview and company research. ICS export lets it land in any calendar.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from itertools import cycle

from pydantic import BaseModel, Field

from .bank import CATEGORIES, MIX, Band, BankItem, Category, load_bank


class Session(BaseModel):
    day: date
    category: Category | str  # str for "mock" / "company"
    title: str
    minutes: int
    url: str | None = None
    item_id: str | None = None
    done: bool = False
    rating: int | None = None  # 1 (hard) .. 3 (easy), for spaced repetition


class PrepPlan(BaseModel):
    application_id: str | None
    title: str
    interview_date: date
    band: Band
    sessions: list[Session] = Field(default_factory=list)


def _pick(band: Band, category: Category, exclude: set[str]) -> list[BankItem]:
    items = [i for i in load_bank() if i.category == category and band in i.levels and not i.themes]
    return [i for i in items if i.id not in exclude] + [i for i in items if i.id in exclude]


def build_plan(
    band: Band,
    interview: date,
    start: date,
    title: str,
    application_id: str | None = None,
    weekday_minutes: int = 60,
    weekend_minutes: int = 120,
    focus_skills: list[str] | None = None,
) -> PrepPlan:
    days = max(1, (interview - start).days)
    plan = PrepPlan(application_id=application_id, title=title, interview_date=interview, band=band)
    study_days = [start + timedelta(d) for d in range(days)]
    final = study_days[-2:] if len(study_days) >= 4 else []
    study = [d for d in study_days if d not in final]
    budget = {c: 0.0 for c in CATEGORIES}
    queues = {c: cycle(_pick(band, c, set()) or [None]) for c in CATEGORIES}
    for d in study:
        minutes = weekend_minutes if d.weekday() >= 5 else weekday_minutes
        while minutes >= 20:
            # the category furthest behind its target share goes next
            total = sum(budget.values()) or 1.0
            cat = max(CATEGORIES, key=lambda c: MIX[band][c] - budget[c] / total)
            item = next(queues[cat])
            if item is None:
                budget[cat] += 1e9  # nothing in bank for this band/category
                continue
            m = min(item.minutes, minutes)
            plan.sessions.append(
                Session(
                    day=d, category=cat, title=item.title, minutes=m, url=item.url, item_id=item.id
                )
            )
            budget[cat] += m
            minutes -= m
    skills = ", ".join((focus_skills or [])[:6])
    for i, d in enumerate(final):
        if i == 0:
            plan.sessions.append(
                Session(
                    day=d,
                    category="mock",
                    minutes=60,
                    title="Mock interview: system design + one behavioural "
                    "story out loud (record yourself)",
                )
            )
        else:
            plan.sessions.append(
                Session(
                    day=d,
                    category="company",
                    minutes=45,
                    title="Company research: read the dossier, the JD again"
                    + (f" (focus: {skills})" if skills else "")
                    + ", prepare 3 questions",
                )
            )
    return plan


class RoutineSlot(BaseModel):
    weekday: int  # 0 = Monday
    category: Category
    minutes: int = 45


DEFAULT_ROUTINE = [
    RoutineSlot(weekday=0, category="dsa"),
    RoutineSlot(weekday=2, category="system_design", minutes=60),
    RoutineSlot(weekday=5, category="behavioural"),
]


def weekly_routine(
    band: Band,
    week_start: date,
    slots: list[RoutineSlot],
    history: dict[str, tuple[date, int | None]],
) -> list[Session]:
    """This week's sessions. `history`: item_id -> (last done, rating 1..3).

    Spaced repetition: never-done items first, then items rated hard (1) after 3 days,
    medium (2) after 7, easy (3) after 21.
    """
    gap = {1: 3, 2: 7, 3: 21, None: 7}
    out: list[Session] = []
    used: set[str] = set()
    for slot in sorted(slots, key=lambda s: s.weekday):
        day = week_start + timedelta(days=slot.weekday)
        same_cat = [
            i
            for i in load_bank()
            if i.category == slot.category and i.id not in used and not i.themes
        ]
        # prefer items for this band; a slot never goes empty just because of the band
        candidates = [i for i in same_cat if band in i.levels] or same_cat

        def due(i: BankItem, day: date = day) -> tuple[int, date]:
            if i.id not in history:
                return (0, date.min)
            last, rating = history[i.id]
            ready = last + timedelta(days=gap[rating])
            return (1 if ready <= day else 2, ready)

        if not candidates:
            continue
        item = min(candidates, key=due)
        used.add(item.id)
        out.append(
            Session(
                day=day,
                category=slot.category,
                title=item.title,
                minutes=slot.minutes,
                url=item.url,
                item_id=item.id,
            )
        )
    return out


def to_ics(sessions: list[Session], title: str, hour: int = 20) -> str:
    """iCalendar text: one event per session at `hour` local time (floating)."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//JobRadar//Prep//EN",
        f"X-WR-CALNAME:{_esc(title)}",
    ]
    for i, s in enumerate(sessions):
        start = datetime.combine(s.day, time(hour, 0))
        end = start + timedelta(minutes=s.minutes)
        desc = s.url or ""
        lines += [
            "BEGIN:VEVENT",
            f"UID:jobradar-{s.day:%Y%m%d}-{i}@jobradar",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{start:%Y%m%dT%H%M%S}",
            f"DTEND:{end:%Y%m%dT%H%M%S}",
            f"SUMMARY:{_esc(f'Prep: {s.title}')}",
            f"DESCRIPTION:{_esc(desc)}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
