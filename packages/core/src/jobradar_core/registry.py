"""Plugin registry backed by Python entry points.

A module package registers implementations in its pyproject.toml, e.g.

    [project.entry-points."jobradar.fit_scorers"]
    rule = "jobradar_fit_score.rule:RuleScorer"

and config.yaml selects one:  modules: { fit_scorer: { impl: rule } }.
Third parties can ship plugins the same way without touching this repo.
"""

from __future__ import annotations

from importlib.metadata import entry_points
from typing import Any

GROUPS = {
    "sources": "jobradar.sources",
    "title_expander": "jobradar.title_expanders",
    "normalizer": "jobradar.normalizers",
    "deduper": "jobradar.dedupers",
    "skill_extractor": "jobradar.skill_extractors",
    "salary_estimator": "jobradar.salary_estimators",
    "fit_scorer": "jobradar.fit_scorers",
    "response_predictor": "jobradar.response_predictors",
    "career_matcher": "jobradar.career_matchers",
    "llm": "jobradar.llm_providers",
    "notifier": "jobradar.notifiers",
}

_manual: dict[str, dict[str, Any]] = {}


class PluginNotFound(LookupError):
    pass


def register(kind: str, name: str, factory: Any) -> None:
    """Programmatic registration (tests, notebooks)."""
    _manual.setdefault(kind, {})[name] = factory


def available(kind: str) -> list[str]:
    eps = {ep.name for ep in entry_points(group=GROUPS[kind])}
    return sorted(eps | set(_manual.get(kind, {})))


def load(kind: str, name: str) -> Any:
    """Return the factory (usually a class) registered as `name` for `kind`."""
    if name in _manual.get(kind, {}):
        return _manual[kind][name]
    for ep in entry_points(group=GROUPS[kind]):
        if ep.name == name:
            return ep.load()
    raise PluginNotFound(f"No {kind} plugin named {name!r}. Available: {available(kind)}")


def create(kind: str, name: str, **options: Any) -> Any:
    return load(kind, name)(**options)
