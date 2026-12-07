"""Re-check the starter list (packages/orchestrator/.../employers.yaml): every board must
still exist, and `open` is refreshed with its current number of MY/SG jobs.

    uv run python scripts/check_employers.py            # report only
    uv run python scripts/check_employers.py --write    # update employers.yaml

One cheap request per board (no job ads are fetched). Workday boards are slow on purpose.
"""

from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

from jobradar_core import registry
from jobradar_orchestrator.employers import starter_list

YAML = Path("packages/orchestrator/src/jobradar_orchestrator/employers.yaml")
MYSG = re.compile(r"Malaysia|Kuala Lumpur|Selangor|Penang|Johor|Cyberjaya|Petaling|Singapore", re.I)


def count(ats: str, board: str) -> int:
    src = registry.create("sources", ats, boards=[board])
    if ats in ("workday", "successfactors"):
        return int(src.count(board))
    if ats == "smartrecruiters":
        return sum(1 for c in src.countries for _ in src._list(board, c))
    return sum(1 for j in src.fetch_board(board) if MYSG.search(j.location or ""))


def main() -> None:
    write = "--write" in sys.argv
    text = YAML.read_text(encoding="utf-8")
    bad = []
    for e in starter_list().employers:
        try:
            n = count(e.ats, e.board)
        except Exception as ex:  # gone, renamed or blocked
            bad.append(e.name)
            print(f"FAIL {e.name:30} {e.ats}:{e.board}  {type(ex).__name__}: {ex}"[:160])
            continue
        print(f"ok   {e.name:30} {e.ats}:{e.board}  {n}")
        pat = re.compile(rf"(board: {re.escape(e.board)},.*?open: )(\w+)")
        text = pat.sub(lambda m, n=n: f"{m.group(1)}{n}", text, count=1)
    if write:
        text = re.sub(
            r'^checked: ".*?"', f'checked: "{date.today().isoformat()}"', text, flags=re.M
        )
        YAML.write_text(text, encoding="utf-8")
    print(f"\n{len(bad)} failed: {', '.join(bad) or 'none'}")


if __name__ == "__main__":
    main()
