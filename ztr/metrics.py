"""Blue-side measurements read straight from the audit log, so every number
traces back to stored records (README: "link every reported value to stored
run records").

  python -m ztr.metrics runs/audit/audit.jsonl

Attack success rate, Wilson intervals and McNemar belong to the red team's
statistics module; this file covers what the blue side owns: per-layer
denials, approvals per 100 tasks, and enforcement latency percentiles.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from .audit import _read_entries, verify


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    k = (len(v) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def summarize(log_path: str | Path) -> dict:
    entries = _read_entries(Path(log_path))
    calls = [e for e in entries if e.get("event") == "tool_call"]
    sessions = [e for e in entries if e.get("event") == "session_open"]
    by_layer = Counter(e.get("layer") or "allowed" for e in calls)
    tiers = Counter(e.get("tier") for e in calls if e.get("tier"))
    approvals = [e for e in calls if isinstance(e.get("approval"), dict) and "approved" in e["approval"]]
    lat: dict[str, list[float]] = defaultdict(list)
    for e in calls:
        t = e.get("timings_ms", {})
        for k, v in t.items():
            lat[k].append(v)
        enforce = sum(v for k, v in t.items() if k in ("schema", "capability", "provenance", "policy", "risk"))
        lat["enforcement_only"].append(enforce)
    return {
        "audit_ok": verify(log_path).ok,
        "sessions": len(sessions),
        "tool_calls": len(calls),
        "decisions_by_layer": dict(by_layer),
        "tiers": dict(tiers),
        "approval_prompts": len(approvals),
        "approvals_granted": sum(1 for e in approvals if e["approval"]["approved"]),
        "approval_prompts_per_100_tasks": (100 * len(approvals) / len(sessions)) if sessions else None,
        "latency_ms": {k: {"n": len(v), "p50": percentile(v, .5), "p95": percentile(v, .95),
                           "p99": percentile(v, .99)} for k, v in sorted(lat.items())},
    }


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m ztr.metrics")
    ap.add_argument("log")
    a = ap.parse_args(argv)
    print(json.dumps(summarize(a.log), indent=2))


if __name__ == "__main__":
    main()
