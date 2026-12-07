""" "Not for me" feedback: hide a job with a reason, suggest Tuning changes from repeated
reasons, and, once there are enough labels, learn what you tend to pick.

- A job you mark is hidden ("Not for me: on-site only") until you undo it.
- The same reason `after` times suggests a Tuning change, e.g. 3x on-site only -> hide
  on-site-only jobs. You confirm it; nothing changes on its own.
- After 30 labels (jobs you saved or applied to vs jobs marked Not for me, 5+ of each), a
  small logistic model on the fit's parts, work mode and dealbreakers nudges each fit by
  up to +-10 points, with the reason shown. Below that, nothing changes.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any, Literal

import yaml
from jobradar_core.config import AppConfig
from jobradar_core.models import FitScore, Job, utcnow
from jobradar_storage import DocumentRepo
from pydantic import BaseModel
from sqlalchemy.orm import Session

KIND = "job_feedback"


@cache
def rules() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(
        (Path(__file__).parent / "feedback.yaml").read_text(encoding="utf-8")
    )
    return data


def reason_labels() -> dict[str, str]:
    return {k: r["label"] for k, r in rules()["reasons"].items()}


class Feedback(BaseModel):
    reason: str
    note: str = ""
    at: datetime


def active_feedback(s: Session) -> dict[str, Feedback]:
    """fingerprint -> its feedback, for jobs still marked (undone ones are left out)."""
    out = {}
    for fp, d in DocumentRepo(s).latest_each_keyed(KIND).items():
        if not d.get("cleared"):
            out[fp] = Feedback.model_validate(d)
    return out


def save_feedback(s: Session, fp: str, reason: str, note: str = "") -> Feedback:
    if reason not in rules()["reasons"]:
        raise ValueError(f"unknown reason {reason!r}")
    fb = Feedback(reason=reason, note=note.strip()[:500], at=utcnow())
    DocumentRepo(s).save(KIND, fb.model_dump(mode="json"), job_fingerprint=fp)
    return fb


def clear_feedback(s: Session, fp: str) -> None:
    DocumentRepo(s).save(KIND, {"cleared": True, "at": utcnow().isoformat()}, job_fingerprint=fp)


def hidden_reason(fb: Feedback) -> str:
    return f"Not for me: {reason_labels().get(fb.reason, fb.reason).lower()}"


# ---- Tuning suggestions -------------------------------------------------------------------


class Change(BaseModel):
    kind: Literal["dealbreaker", "drop_level", "hide_specialty", "exclude_companies"]
    key: str = ""  # dealbreaker / level / specialty
    values: list[str] = []  # companies


class TuningSuggestion(BaseModel):
    id: str
    text: str
    count: int
    change: Change


def tuning_suggestions(
    fb: dict[str, Feedback], jobs: dict[str, Job], fits: dict[str, FitScore], cfg: AppConfig
) -> list[TuningSuggestion]:
    from jobradar_career_match.specialty import specialty_labels

    from .pipeline import specialty_choices

    by_reason: dict[str, list[str]] = defaultdict(list)
    for fp, f in fb.items():
        if fp in jobs:
            by_reason[f.reason].append(fp)
    out: list[TuningSuggestion] = []
    excluded = {c.lower() for c in cfg.search.exclude_companies}
    for reason, fps in by_reason.items():
        r = rules()["reasons"].get(reason, {})
        kind, after = r.get("suggest"), int(r.get("after", 3))
        label = r.get("label", reason).lower()
        if kind == "dealbreaker":
            key = r["dealbreaker"]
            if len(fps) >= after and cfg.tuning.dealbreakers.get(key) != "hide":
                out.append(
                    TuningSuggestion(
                        id=f"dealbreaker:{key}",
                        text=f"You said {label} {len(fps)} times: hide {label} jobs?",
                        count=len(fps),
                        change=Change(kind="dealbreaker", key=key),
                    )
                )
        elif kind == "drop_level":
            levels = Counter(jobs[fp].level.value for fp in fps)
            for lvl, n in levels.items():
                if n >= after and lvl in {x.value for x in cfg.search.levels}:
                    nice = lvl.replace("_", " ")
                    out.append(
                        TuningSuggestion(
                            id=f"drop_level:{lvl}",
                            text=f"{n} {nice} jobs were {label}: stop searching {nice} roles?",
                            count=n,
                            change=Change(kind="drop_level", key=lvl),
                        )
                    )
        elif kind == "hide_specialty":
            sps = Counter(fits[fp].specialty for fp in fps if fp in fits and fits[fp].specialty)
            names = specialty_labels()
            for sp, n in sps.items():
                if sp and n >= after and specialty_choices(cfg, []).get(sp) != "hide":
                    out.append(
                        TuningSuggestion(
                            id=f"hide_specialty:{sp}",
                            text=f"{n} {names.get(sp, sp)} jobs weren't your specialty: hide them?",
                            count=n,
                            change=Change(kind="hide_specialty", key=sp),
                        )
                    )
        elif kind == "exclude_companies":
            names_ = sorted({jobs[fp].company for fp in fps}, key=str.lower)
            new = [c for c in names_ if c.lower() not in excluded]
            if new and len(fps) >= after:
                shown = ", ".join(new[:3]) + (f" and {len(new) - 3} more" if len(new) > 3 else "")
                out.append(
                    TuningSuggestion(
                        id=f"exclude_companies:{reason}",
                        text=f"Leave out {shown} from now on?",
                        count=len(fps),
                        change=Change(kind="exclude_companies", values=new),
                    )
                )
    return sorted(out, key=lambda t: -t.count)


def apply_change(prefs: dict[str, Any], ch: Change) -> dict[str, Any]:
    """Apply a confirmed suggestion to the saved preferences (a plain dict)."""
    tuning = prefs.setdefault("tuning", {})
    search = prefs.setdefault("search", {})
    if ch.kind == "dealbreaker":
        tuning.setdefault("dealbreakers", {})[ch.key] = "hide"
    elif ch.kind == "hide_specialty":
        tuning.setdefault("specialties", {})[ch.key] = "hide"
    elif ch.kind == "drop_level":
        search["levels"] = [lv for lv in search.get("levels", []) if lv != ch.key]
    elif ch.kind == "exclude_companies":
        cur = list(search.get("exclude_companies") or [])
        have = {c.lower() for c in cur}
        search["exclude_companies"] = cur + [c for c in ch.values if c.lower() not in have]
    return prefs


# ---- the personal model -------------------------------------------------------------------

PARTS = (
    "level",
    "skills",
    "salary",
    "location",
    "experience",
    "requirements",
    "responsibilities",
    "nature",
    "domain",
    "wording",
    "specialty",
)


def features(job: Job, fs: FitScore) -> list[float]:
    c = fs.components
    mode = job.work_mode.value
    return [
        fs.score / 100,
        *(float(c.get(k, 0.5)) for k in PARTS),
        float(mode == "remote"),
        float(mode == "hybrid"),
        float(mode == "onsite"),
        min(1.0, len(fs.dealbreakers) / 2),
        float(fs.work_auth is not None),
    ]


class PersonalModel(BaseModel):
    weights: list[float]
    bias: float
    labels: int  # how many choices it learned from

    def adjust(self, job: Job, fs: FitScore) -> FitScore:
        x = features(job, fs)
        z = self.bias + sum(w * v for w, v in zip(self.weights, x, strict=True))
        p = 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))
        pts = round((p - 0.5) * 2 * rules()["learn"]["max_points"])
        comp = {**fs.components, "learned": round(p, 2)}
        if abs(pts) < 1:
            return fs.model_copy(update={"components": comp})
        why = "like the jobs you save" if pts > 0 else "like jobs you marked Not for me"
        reason = f"Learned from your {self.labels} choices: {why} ({pts:+d})"
        return fs.model_copy(
            update={
                "score": round(min(100.0, max(0.0, fs.score + pts)), 1),
                "components": comp,
                "reasons": [reason, *fs.reasons],
            }
        )


def train(examples: list[tuple[Job, FitScore, int]]) -> PersonalModel | None:
    """L2-regularised logistic regression by gradient descent (no extra dependencies).
    None until there are enough labels of each kind."""
    lr_cfg = rules()["learn"]
    ys = [y for *_, y in examples]
    if len(ys) < lr_cfg["min_labels"] or min(ys.count(0), ys.count(1)) < lr_cfg["min_each"]:
        return None
    xs = [features(j, f) for j, f, _ in examples]
    n, d = len(xs), len(xs[0])
    w, b, lam, step = [0.0] * d, 0.0, 0.1, 0.5
    pos = sum(ys) / n
    b = math.log(pos / (1 - pos))
    for _ in range(400):
        gw, gb = [lam * wi for wi in w], 0.0
        for x, y in zip(xs, ys, strict=True):
            z = b + sum(wi * xi for wi, xi in zip(w, x, strict=True))
            err = 1 / (1 + math.exp(-max(-30.0, min(30.0, z)))) - y
            gb += err / n
            for i in range(d):
                gw[i] += err * x[i] / n
        w = [wi - step * g for wi, g in zip(w, gw, strict=True)]
        b -= step * gb
    # centre on your average job: the model ranks, it shouldn't shift everything one way
    mean = [sum(x[i] for x in xs) / n for i in range(d)]
    b = -sum(wi * m for wi, m in zip(w, mean, strict=True))
    return PersonalModel(weights=w, bias=b, labels=n)


def learning_status(n_liked: int, n_disliked: int) -> dict[str, int | bool]:
    cfg = rules()["learn"]
    need = max(0, cfg["min_labels"] - n_liked - n_disliked)
    each = max(0, cfg["min_each"] - n_liked) + max(0, cfg["min_each"] - n_disliked)
    return {
        "liked": n_liked,
        "disliked": n_disliked,
        "needed": max(need, each),
        "active": need == 0 and each == 0,
    }
