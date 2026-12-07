"""Text files must be read and written as UTF-8 explicitly.

Without `encoding=`, Python uses the OS default: cp1252 on Windows, which garbles or
crashes on the non-ASCII text in our YAML rules, fixtures and your config.yaml.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CALL = re.compile(r"\.(read_text|write_text)\(")


def _args(src: str, start: int) -> str:
    """The text inside the call's parentheses, from just after its `(`."""
    depth = 1
    for i in range(start, len(src)):
        depth += {"(": 1, ")": -1}.get(src[i], 0)
        if depth == 0:
            return src[start:i]
    return src[start:]


def bare_calls(src: str) -> list[int]:
    """Line numbers of read_text/write_text calls that don't name an encoding."""
    return [
        src.count("\n", 0, m.start()) + 1
        for m in CALL.finditer(src)
        if "encoding" not in _args(src, m.end())
    ]


def test_guard_sees_whole_calls() -> None:
    assert bare_calls('p.read_text()\nq.write_text(json.dumps(x) + "\\n")') == [1, 2]
    assert bare_calls('p.read_text(\n    encoding="utf-8"\n)') == []
    assert bare_calls('p.write_text(f(x), encoding="utf-8")') == []


def test_text_io_names_utf8() -> None:
    offenders = []
    for top in ("packages", "apps", "scripts"):
        for f in (ROOT / top).rglob("*.py"):
            if f == Path(__file__).resolve() or any(
                p in {".venv", "node_modules"} for p in f.parts
            ):
                continue
            for n in bare_calls(f.read_text(encoding="utf-8")):
                offenders.append(f"{f.relative_to(ROOT)}:{n}")
    assert not offenders, "add encoding='utf-8': " + ", ".join(offenders)
