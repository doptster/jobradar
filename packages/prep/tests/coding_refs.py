"""Reference solutions for coding.yaml's problems, in Python. test_coding.py checks every
test case in coding.yaml against them, so a wrong expected value can't ship."""

from __future__ import annotations

from collections import Counter, OrderedDict
from typing import Any


class LRUCache:
    def __init__(self, capacity: int) -> None:
        self.cap, self.d = capacity, OrderedDict[Any, Any]()

    def get(self, key: Any) -> Any:
        if key not in self.d:
            return -1
        self.d.move_to_end(key)
        return self.d[key]

    def put(self, key: Any, value: Any) -> None:
        self.d[key] = value
        self.d.move_to_end(key)
        if len(self.d) > self.cap:
            self.d.popitem(last=False)


class RateLimiter:
    def __init__(self, limit: int, window_ms: int) -> None:
        self.limit, self.window, self.hits = limit, window_ms, list[int]()

    def allow(self, t: int) -> bool:
        self.hits = [h for h in self.hits if h > t - self.window]
        if len(self.hits) < self.limit:
            self.hits.append(t)
            return True
        return False


def mergeIntervals(intervals: list[list[int]]) -> list[list[int]]:
    out: list[list[int]] = []
    for a, b in sorted(intervals):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def buildOrder(deps: dict[str, list[str]]) -> list[str] | None:
    nodes = set(deps) | {d for ds in deps.values() for d in ds}
    need = {n: set(deps.get(n, [])) for n in nodes}
    order: list[str] = []
    while need:
        ready = sorted(n for n, ds in need.items() if not ds)
        if not ready:
            return None
        n = ready[0]
        order.append(n)
        del need[n]
        for ds in need.values():
            ds.discard(n)
    return order


def topWords(words: list[str], k: int) -> list[str]:
    c = Counter(words)
    return sorted(c, key=lambda w: (-c[w], w))[:k]


def applyTransfers(balances: dict[str, int], transfers: list[dict[str, Any]]) -> dict[str, Any]:
    bal, seen, rejected = dict(balances), set[str](), list[str]()
    for t in transfers:
        if t["id"] in seen:
            continue
        seen.add(t["id"])
        if (
            t["from"] not in bal
            or t["to"] not in bal
            or t["amount"] <= 0
            or bal[t["from"]] < t["amount"]
        ):
            rejected.append(t["id"])
        else:
            bal[t["from"]] -= t["amount"]
            bal[t["to"]] += t["amount"]
    return {"balances": bal, "rejected": rejected}


def funnelCounts(events: list[dict[str, Any]], steps: list[str]) -> list[int]:
    by_user: dict[str, list[tuple[int, int, str]]] = {}
    for i, e in enumerate(events):
        by_user.setdefault(e["user"], []).append((e["t"], i, e["step"]))
    counts = [0] * len(steps)
    for evs in by_user.values():
        idx = 0
        for _, _, step in sorted(evs):
            if idx < len(steps) and step == steps[idx]:
                idx += 1
        for j in range(idx):
            counts[j] += 1
    return counts


def packChunks(paragraphs: list[str], maxWords: int) -> list[list[int]]:
    chunks: list[list[int]] = []
    used = 0
    for i, p in enumerate(paragraphs):
        n = len(p.split())
        if chunks and used + n <= maxWords:
            chunks[-1].append(i)
            used += n
        else:
            chunks.append([i])
            used = n
    return chunks
