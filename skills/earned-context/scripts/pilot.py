#!/usr/bin/env python3
"""Measure pre-lock spread on one dedicated non-evaluation task, without pruning.

usage: pilot.py PREREG REPO BASE CONDITION --reps 3 [--out RESULTS_JSON]
Refuses any existing lock, including stale locks. Never changes/locks the plan.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import tempfile
from pathlib import Path

import blind
import conditions
import judge
import leak_audit
import run
import score
from common import PreregError, dump, load_prereg


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("prereg", type=Path)
    ap.add_argument("repo", type=Path)
    ap.add_argument("base")
    ap.add_argument("condition")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    if a.prereg.with_suffix(a.prereg.suffix + ".lock").exists():
        print("PILOT REFUSED: prereg has a lock; margin cannot be tuned after locking.", file=sys.stderr)
        return 1
    if a.out and a.out.resolve() in {a.prereg.resolve(), a.prereg.with_suffix(a.prereg.suffix + '.lock').resolve()}:
        print("PILOT REFUSED: output cannot overwrite prereg or its lock.", file=sys.stderr)
        return 1
    try:
        pr = load_prereg(a.prereg, require_lock=False)
        if a.reps < 3 or len(pr["tasks"]) != 1:
            raise PreregError("use at least 3 replicates and exactly one dedicated non-evaluation task")
        if a.condition not in pr["conditions"]:
            raise PreregError("unknown condition")
        if not pr.get("agent", {}).get("cmd") or not pr.get("judge", {}).get("cmd"):
            raise PreregError("agent and judge commands are required")
        if pr["scoring"].get("judge_repeat_frac", 0.2) <= 0:
            raise PreregError("judge repeats are required to estimate noise")
        cap = pr.get("budget", {}).get("max_agent_runs")
        if cap is not None and a.reps > cap:
            raise PreregError("pilot exceeds budget.max_agent_runs")
    except (PreregError, ValueError) as exc:
        print(f"PILOT ERROR: {exc}", file=sys.stderr)
        return 1
    experiment = copy.deepcopy(pr)
    experiment["order"] = [a.condition]
    experiment["replicates"] = a.reps
    with tempfile.TemporaryDirectory(prefix="earned-context-pilot-") as td:
        work = Path(td)
        spec = pr["conditions"][a.condition]
        files = conditions.select(conditions.snapshot(a.repo, spec.get("base", a.base)),
                                  pr["text_under_test"], spec["keep"])
        for path, data in files.items():
            dest = work / "conditions" / a.condition / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        if run.execute(experiment, work / "conditions", work / "runs"):
            return 1
        if leak_audit.review(pr, work / "runs", work / "leaks.json"):
            return 1
        if blind.prepare(pr, work / "runs", work / "blinded", work / "key.json"):
            return 1
        if judge.grade(pr, work / "blinded", work / "judge.json"):
            return 1
        key = json.loads((work / "key.json").read_text())
        grades = json.loads((work / "judge.json").read_text())
        repeat = json.loads((work / "judge.repeat.json").read_text())
        values = [{"replicate": row["replicate"],
                   "score": score.run_score(pr["scoring"], grades[bid]["score"], row["probe"]["frac"])}
                  for bid, row in key.items()]
        values.sort(key=lambda row: row["replicate"])
        spread = max(row["score"] for row in values) - min(row["score"] for row in values)
        noise = score.weighted_judge_noise(pr["scoring"], grades, repeat)
        result = {"condition": a.condition, "runs": values, "spread": spread,
                  "judge_noise": noise, "suggested_margin": max(spread, noise),
                  "strict_margin_must_exceed": noise, "pilot_only": True}
    for row in values:
        print(f"replicate {row['replicate']}: score={row['score']:.3f}")
    print(json.dumps(result, indent=2))
    print("Observed lower bound only: the final margin must also be strictly greater than judge noise. "
          "Choose it before locking; this pilot never prunes or modifies the plan.")
    if a.out:
        dump(result, a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
