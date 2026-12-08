"""Rule-based title taxonomy: classify a title and expand seed titles across levels.

Families group roles that are interchangeable career moves. Engineering covers both
the IC ladder (Senior -> Staff -> Principal) and the management ladder
(EM -> Head -> Director -> VP -> CTO); `track` tells them apart.
"""

from __future__ import annotations

import re

from jobradar_core.contracts import TitleInfo
from jobradar_core.models import Level, Track

ENGINEERING = "engineering"
DATA = "data"
PRODUCT = "product"
DESIGN = "design"

_I = re.IGNORECASE

# Ordered: first match wins.
_FAMILY_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        PRODUCT,
        re.compile(
            r"\bproduct (manager|owner|lead|director)|\bhead of product|\bcpo\b|"
            r"\bvp,? (of )?product",
            _I,
        ),
    ),
    (
        DESIGN,
        re.compile(
            r"\b(ux|ui|product|visual|interaction) designer|\bdesign (lead|manager)|"
            r"\bhead of design",
            _I,
        ),
    ),
    (
        DATA,
        re.compile(
            r"\bdata scien|\bdata analy|\banalytics (engineer|manager|lead)|"
            r"\bhead of data|\bbusiness intelligence",
            _I,
        ),
    ),
    (
        ENGINEERING,
        re.compile(
            r"\b(software|backend|back-end|frontend|front-end|full[- ]?stack|mobile|ios|android|"
            r"platform|infrastructure|infra|cloud|devops|site reliability|sre|security|data|"
            r"machine learning|ml|ai|qa|test automation|web|application|systems|blockchain|"
            r"api|golang|java|python|node|react|kotlin)\b.*\b(engineer|developer|architect)|"
            r"\b(engineer|developer|programmer)\b|\bswe\b|\bsre\b|\btech(nical)? lead\b|"
            r"\bengineering (manager|lead|director)|\b(head|director|vp|vice president),? (of )?"
            r"(engineering|technology|software)|\bcto\b|\bchief technology officer|"
            # the role named after the kind: "Architect - Blockchain", "Developer (Java)"
            r"\b(engineer|developer|architect)\b.*\b(software|backend|frontend|full[- ]?stack|"
            r"blockchain|cloud|platform|devops|microservices?|java|golang|python|kotlin)\b|"
            # "Engineering and Solutioning Lead"
            r"\bengineering\b[\w ,&/]{0,30}\b(lead|manager|director)\b|"
            # banks and enterprises say "development" for software engineering
            r"\b(software|web|application|applications|app|mobile|it|systems?|technical|"
            r"java|frontend|backend|full[- ]?stack) development\b|"
            r"\b(head|director|vp|vice president|lead|manager),? (of )?development\b|"
            r"\bdevelopment (lead|manager)\b|"
            r"\bembedded (software|systems?|firmware)\b|"
            r"\b(team|squad|chapter) lead\b.*\btech(nology)?\b|"
            r"\b(angular(js)?|vue(\.?js)?|react(\.?js)?|node\.?js)\b",
            _I,
        ),
    ),
]
# Business words that look like an engineering title's but aren't ("Software Engineer
# (Point of Sales)" is software; "Sales Engineer" is not).
_DOMAIN_PHRASES = re.compile(r"\bpoint[- ]of[- ]sales?\b", _I)

# Titles containing "engineer" that are not software engineering.
_NON_SOFTWARE = re.compile(
    r"\b(civil|mechanical|electrical|electronics?|chemical|structural|process|manufacturing|"
    r"maintenance|facilit(y|ies)|field service|sales|pre-?sales|solutions? sales|quality|"
    r"hardware|asic|rtl|fpga|analog|rf|layout|design verification|verification|"
    r"semiconductor|wafer|yield|equipment|hvac|mep|piping|marine|aerospace|automotive|"
    r"biomedical|environmental|geotechnical|production|plant|instrumentation|construction|"
    r"audio|av|customer engineer|planning|packaging|test eng(ineer|ineering)?|pdct|aoi|"
    # "development" that isn't software
    r"business development|learning (and|&) development|l&d|organi[sz]ational development|"
    r"talent development|leadership development|community development|property|real estate|"
    r"fund ?raising)\b",
    _I,
)

# A title that says what kind of software engineering it is needs no further evidence.
_SOFTWARE_TITLE = re.compile(
    r"\b(software|backend|back-end|frontend|front-end|full[- ]?stack|mobile|ios|android|"
    r"platform|infrastructure|cloud|devops|site reliability|sre|data|machine learning|ml|ai|"
    r"web|application|api|security|golang|java|python|node|react|kotlin|swe|"
    r"(head|director|vp|vice president),? (of )?software|cto|chief technology officer|"
    r"developer|programmer|blockchain|test automation|embedded software|"
    r"angular(js)?|vue(\.?js)?|react(\.?js)?|node\.?js)\b",
    _I,
)
_SOFTWARE_EVIDENCE = re.compile(
    r"\b(software|microservices?|api|backend|frontend|cloud|aws|gcp|azure|kubernetes|docker|"
    r"python|java|golang|go|typescript|javascript|react|node|kotlin|scala|rust|sql|ci/cd|"
    r"git|distributed systems?|system design|code reviews?|"
    # software delivery words, so management roles that talk process rather than tech
    # ("Head of Engineering": sprints, code reviews, squads) aren't mistaken for non-software
    r"sprints?|scrum|agile|squads?|debug\w*|deploy\w*|saas|devops|tech stack|"
    r"product engineering|engineering teams?)\b",
    _I,
)

_LEVEL_RULES: list[tuple[Level, re.Pattern[str]]] = [
    (Level.CXO, re.compile(r"\b(cto|chief [a-z ]*officer)\b", _I)),
    (Level.VP, re.compile(r"\b(vp|vice president|svp|evp)\b", _I)),
    (Level.DIRECTOR, re.compile(r"\bdirector\b", _I)),
    (Level.HEAD, re.compile(r"\bhead of\b|\bhead,", _I)),
    (
        Level.SENIOR_MANAGER,
        re.compile(
            r"\b(senior|sr\.?|snr\.?) (engineering |software )?manager\b|"
            r"\bmanager of managers\b",
            _I,
        ),
    ),
    (
        Level.MANAGER,
        re.compile(
            r"\b(engineering|software|development|dev|technical|tech|qa|"
            r"platform|infrastructure) manager\b|\bmanager,? (software|"
            r"engineering)\b|\bem\b",
            _I,
        ),
    ),
    (Level.PRINCIPAL, re.compile(r"\b(principal|distinguished|fellow)\b", _I)),
    (Level.STAFF, re.compile(r"\b(staff|senior staff)\b", _I)),
    (Level.LEAD, re.compile(r"\b(lead|tech lead|team lead|technical lead|chapter lead)\b", _I)),
    (Level.SENIOR, re.compile(r"\b(senior|sr\.?|snr\.?|iii|iv|level 3|l3|l4)\b", _I)),
    (
        Level.JUNIOR,
        re.compile(
            r"\b(junior|jr\.?|graduate|grad|entry[- ]level|associate|intern|"
            r"trainee|apprentice|i)\b",
            _I,
        ),
    ),
]

_MANAGEMENT = {Level.MANAGER, Level.SENIOR_MANAGER, Level.HEAD, Level.DIRECTOR, Level.VP, Level.CXO}

# Canonical titles used to expand a search across levels, per family.
TEMPLATES: dict[str, dict[Level, list[str]]] = {
    ENGINEERING: {
        Level.SENIOR: ["Senior Software Engineer", "Senior Backend Engineer"],
        Level.LEAD: ["Lead Engineer", "Tech Lead"],
        Level.STAFF: ["Staff Engineer", "Staff Software Engineer"],
        Level.PRINCIPAL: ["Principal Engineer"],
        Level.MANAGER: ["Engineering Manager"],
        Level.SENIOR_MANAGER: ["Senior Engineering Manager"],
        Level.HEAD: ["Head of Engineering"],
        Level.DIRECTOR: ["Director of Engineering"],
        Level.VP: ["VP of Engineering"],
        Level.CXO: ["CTO"],
    },
    DATA: {
        Level.SENIOR: ["Senior Data Scientist"],
        Level.LEAD: ["Lead Data Scientist"],
        Level.STAFF: ["Staff Data Scientist"],
        Level.PRINCIPAL: ["Principal Data Scientist"],
        Level.MANAGER: ["Data Science Manager"],
        Level.HEAD: ["Head of Data"],
        Level.DIRECTOR: ["Director of Data"],
    },
    PRODUCT: {
        Level.SENIOR: ["Senior Product Manager"],
        Level.LEAD: ["Lead Product Manager"],
        Level.PRINCIPAL: ["Principal Product Manager"],
        Level.HEAD: ["Head of Product"],
        Level.DIRECTOR: ["Director of Product"],
        Level.VP: ["VP of Product"],
    },
    DESIGN: {
        Level.SENIOR: ["Senior Product Designer"],
        Level.LEAD: ["Lead Product Designer"],
        Level.HEAD: ["Head of Design"],
    },
}

# Default band when the user gives no levels: their seed level plus neighbours.
_LADDER = [
    Level.JUNIOR,
    Level.MID,
    Level.SENIOR,
    Level.LEAD,
    Level.STAFF,
    Level.PRINCIPAL,
    Level.MANAGER,
    Level.SENIOR_MANAGER,
    Level.HEAD,
    Level.DIRECTOR,
    Level.VP,
    Level.CXO,
]


class TaxonomyExpander:
    name = "taxonomy"
    version = "0.1.2"

    def __init__(self, extra_titles: dict[str, list[str]] | None = None, **_: object) -> None:
        """`extra_titles` lets config add synonyms per level, e.g. {"staff": ["Staff SRE"]}."""
        self.extra = {Level(k): v for k, v in (extra_titles or {}).items()}

    def family(self, title: str) -> str | None:
        for fam, rx in _FAMILY_RULES:
            if rx.search(title):
                if fam == ENGINEERING and _NON_SOFTWARE.search(_DOMAIN_PHRASES.sub("", title)):
                    return None
                return fam
        return None

    def level(self, title: str) -> Level:
        for lvl, rx in _LEVEL_RULES:
            if rx.search(title):
                return lvl
        return Level.MID if self.family(title) else Level.UNKNOWN

    def classify(self, title: str, description: str = "") -> TitleInfo:
        fam = self.family(title)
        if (
            fam == ENGINEERING
            and description
            and not _SOFTWARE_TITLE.search(title)
            and len(set(m.lower() for m in _SOFTWARE_EVIDENCE.findall(description))) < 3
        ):
            fam = None  # e.g. "Staff Engineer" at a fab with no software in the JD
        lvl = self.level(title)
        if lvl in _MANAGEMENT:
            track = Track.MANAGEMENT
        elif fam is None:
            track = Track.UNKNOWN
        else:
            track = Track.IC
        return TitleInfo(family=fam, level=lvl, track=track)

    def expand(self, seed_titles: list[str], levels: list[Level]) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()

        def add(t: str) -> None:
            if t.lower() not in seen:
                seen.add(t.lower())
                out.append(t)

        for seed in seed_titles:
            add(seed)
        for seed in seed_titles:
            info = self.classify(seed)
            if info.family is None:
                continue
            band = levels or self._neighbours(info.level)
            for lvl in band:
                for t in TEMPLATES.get(info.family, {}).get(lvl, []):
                    add(t)
                for t in self.extra.get(lvl, []):
                    add(t)
        return out

    @staticmethod
    def _neighbours(level: Level) -> list[Level]:
        if level not in _LADDER:
            return []
        i = _LADDER.index(level)
        return _LADDER[max(0, i - 1) : i + 2]
