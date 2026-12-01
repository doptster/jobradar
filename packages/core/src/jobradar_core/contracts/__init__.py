"""Module contracts (Protocols). Implementations live in feature packages.

Each module package implements exactly one of these and is selected via config.
Contract test suites in `jobradar_core.testing` verify any implementation.
"""

from .enrichment import Deduper, Normalizer, SkillExtractor
from .llm import LLMMessage, LLMProvider
from .scoring import CareerMatcher, FitScorer, ResponsePredictor, SalaryEstimator
from .sources import JobSource
from .taxonomy import TitleExpander, TitleInfo

__all__ = [
    "CareerMatcher",
    "Deduper",
    "FitScorer",
    "JobSource",
    "LLMMessage",
    "LLMProvider",
    "Normalizer",
    "ResponsePredictor",
    "SalaryEstimator",
    "SkillExtractor",
    "TitleExpander",
    "TitleInfo",
]
