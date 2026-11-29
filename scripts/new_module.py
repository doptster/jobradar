#!/usr/bin/env python3
"""Scaffold a new feature module that plugs into the registry.

    uv run scripts/new_module.py fit-score --kind fit_scorer --impl rule --cls RuleScorer
    uv run scripts/new_module.py sources-ats --kind sources --impl greenhouse --cls GreenhouseSource --parent sources

Creates packages/[parent/]<name>/ with pyproject (entry point), impl stub, contract test,
README and CHANGELOG. Then run `uv sync --all-packages`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "core" / "src"))
from jobradar_core.registry import GROUPS  # noqa: E402

CONTRACT = {
    "sources": "JobSource",
    "title_expander": "TitleExpander",
    "normalizer": "Normalizer",
    "deduper": "Deduper",
    "skill_extractor": "SkillExtractor",
    "salary_estimator": "SalaryEstimator",
    "fit_scorer": "FitScorer",
    "response_predictor": "ResponsePredictor",
    "llm": "LLMProvider",
}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("name")
    p.add_argument("--kind", required=True, choices=sorted(GROUPS))
    p.add_argument("--impl", required=True, help="plugin name used in config.yaml")
    p.add_argument("--cls", required=True, help="implementation class name")
    p.add_argument("--parent", default="", help="sub-folder under packages/, e.g. sources")
    p.add_argument("--description", default="")
    a = p.parse_args()

    pkg = "jobradar_" + a.name.replace("-", "_")
    mod = a.impl.replace("-", "_")
    base = ROOT / "packages" / a.parent / a.name
    if base.exists():
        sys.exit(f"{base} already exists")
    (base / "src" / pkg).mkdir(parents=True)
    (base / "tests").mkdir()
    contract = CONTRACT[a.kind]
    desc = a.description or f"JobRadar {a.kind} module ({contract})"

    (base / "pyproject.toml").write_text(f'''[project]
name = "jobradar-{a.name}"
version = "0.1.0"
description = "{desc}"
requires-python = ">=3.12"
dependencies = ["jobradar-core"]

[project.entry-points."{GROUPS[a.kind]}"]
{a.impl} = "{pkg}.{mod}:{a.cls}"

[tool.uv.sources]
jobradar-core = {{ workspace = true }}

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/{pkg}"]
''')
    (base / "src" / pkg / "__init__.py").write_text(
        f'from .{mod} import {a.cls}\n\n__all__ = ["{a.cls}"]\n'
    )
    (
        base / "src" / pkg / f"{mod}.py"
    ).write_text(f'''"""{a.cls}: implements `jobradar_core.contracts.{contract}`."""

from __future__ import annotations


class {a.cls}:
    name = "{a.impl}"
    version = "0.1.0"

    def __init__(self, **options: object) -> None:
        self.options = options

    # TODO: implement the {contract} protocol methods
''')
    (
        base / "tests" / f"test_{mod}.py"
    ).write_text(f"""from jobradar_core.contracts import {contract}
from {pkg} import {a.cls}


def test_implements_contract() -> None:
    assert isinstance({a.cls}(), {contract})
""")
    (base / "README.md").write_text(f"""# jobradar-{a.name}

{desc}.

- **Contract:** `jobradar_core.contracts.{contract}`
- **Plugin:** `{a.impl}` (entry point group `{GROUPS[a.kind]}`)
- **Select it** in `config.yaml`: `modules: {{ {a.kind}: {{ impl: {a.impl} }} }}`
""")
    (base / "CHANGELOG.md").write_text("# Changelog\n\n## 0.1.0\n- Initial scaffold.\n")
    print(f"created {base.relative_to(ROOT)} — now run: uv sync --all-packages")


if __name__ == "__main__":
    main()
