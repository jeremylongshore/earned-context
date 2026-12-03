#!/usr/bin/env python3
"""Pre-aggregate failures across an unblinded ablation so the failure-analyst
reads clusters, not 18 transcripts.

usage: cluster_failures.py ABLATION_DIR [--min-runs 2]
Reads ABLATION_DIR/{key.json,judge.json,runs/*/probe.log}. Clusters:
  probe  - identical "FAIL: <name>" lines from probe output
  judge  - rubric deductions: rationale sentences from below-median runs,
           grouped by their normalized leading words
Prints JSON sorted by run count; `recurring` = seen in >= min-runs runs.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
from collections import defaultdict
from pathlib import Path

FAIL = re.compile(r"^\s*(?:FAIL(?:ED)?|✗)[:\s]+(.+?)\s*$", re.M)


def norm(sentence: str, words: int = 5) -> str:
    toks = re.findall(r"[a-z]+", sentence.lower())
    return " ".join(t for t in toks if len(t) > 2)[:80] if toks else ""


def cluster(abl: Path, min_runs: int) -> dict:
    key = json.loads((abl / "key.json").read_text())
    judge = json.loads((abl / "judge.json").read_text())
    probe, deduct = defaultdict(set), defaultdict(set)
    by_run = {k["run"]: (bid, k) for bid, k in key.items()}
    med = statistics.median(j["score"] for j in judge.values()) if judge else 0
    for run, (bid, k) in by_run.items():
        log = abl / "runs" / run / "probe.log"
        if log.exists():
            for name in FAIL.findall(log.read_text(errors="ignore")):
                probe[(k["task"], name)].add(run)
        j = judge.get(bid)
        if j and j["score"] < med:
            for sent in re.split(r"(?<=[.;])\s+", j.get("rationale", "")):
                if norm(sent):
                    deduct[(k["task"], " ".join(norm(sent).split()[:5]))].add(run)

    def rows(d, kind):
        return [{"kind": kind, "task": t, "signature": s, "runs": sorted(r), "count": len(r),
                 "conditions": sorted({key[by_run[x][0]]["condition"] for x in r}),
                 "recurring": len(r) >= min_runs} for (t, s), r in d.items()]
    out = sorted(rows(probe, "probe") + rows(deduct, "judge"), key=lambda r: (-r["count"], r["signature"]))
    return {"clusters": out, "recurring": [c for c in out if c["recurring"]]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("ablation", type=Path)
    ap.add_argument("--min-runs", type=int, default=2)
    a = ap.parse_args(argv)
    print(json.dumps(cluster(a.ablation, a.min_runs), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
