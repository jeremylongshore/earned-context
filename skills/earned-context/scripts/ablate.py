#!/usr/bin/env python3
"""Deterministic orchestrator for the ablation (phase 3). No LLM decides the
order, skips a gate, or sees the key before grading finishes.

usage: ablate.py PREREG REPO BASE_REF WORKDIR [--until STAGE]

stages: calibrate -> conditions -> run -> leaks -> blind -> judge -> score
State lives in WORKDIR/state.json. Every completed stage records a hash of its
outputs; any later invocation aborts if a finished stage's outputs, the
prereg, or the resolved base commit changed. Re-running resumes from the
first unfinished stage (`run` resumes missing replicates).
Run it in CI (see .github/workflows/ablate.yml) so the interactive session
never has key.json within reach; only WORKDIR/report is uploaded.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path

import blind
import calibrate_probes
import conditions
import judge
import leak_audit
import run
import score
from common import PreregError, dump, load_prereg, sha256_file

STAGES = ["calibrate", "conditions", "run", "leaks", "blind", "judge", "score"]


def tree_hash(paths: list[Path]) -> str:
    h = hashlib.sha256()
    for root in paths:
        files = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file()) if root.exists() else []
        for f in files:
            h.update(str(f.relative_to(root.parent)).encode() + b"\0" + f.read_bytes())
    return h.hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("prereg", type=Path)
    ap.add_argument("repo", type=Path)
    ap.add_argument("base")
    ap.add_argument("workdir", type=Path)
    ap.add_argument("--until", choices=STAGES, default="score")
    a = ap.parse_args(argv)
    w = a.workdir
    w.mkdir(parents=True, exist_ok=True)
    try:
        pr = load_prereg(a.prereg)
    except PreregError as e:
        print(f"PREREG ERROR: {e}", file=sys.stderr)
        return 1
    base_sha = subprocess.run(["git", "rev-parse", a.base], cwd=a.repo, capture_output=True, text=True).stdout.strip()
    if not base_sha:
        print(f"cannot resolve {a.base}", file=sys.stderr)
        return 1

    # Pinned per-condition bases (e.g. A0) are part of the experiment's identity too.
    pinned = {c: subprocess.run(["git", "rev-parse", v["base"]], cwd=a.repo, capture_output=True,
                                text=True).stdout.strip() for c, v in pr["conditions"].items() if v.get("base")}
    if any(not s for s in pinned.values()):
        print(f"cannot resolve pinned condition bases: {pinned}", file=sys.stderr)
        return 1
    P = str(a.prereg)
    conds, runs, blinded = w / "conds", w / "runs", w / "blinded"
    key, judge_out, leaks = w / "sealed" / "key.json", w / "judge.json", w / "leaks.json"
    outputs = {"calibrate": [w / "calibration.json"], "conditions": [conds], "run": [runs], "leaks": [leaks],
               "blind": [blinded, key], "judge": [judge_out, w / "judge.repeat.json"], "score": [w / "report"]}

    def do(stage: str) -> int:
        if stage == "calibrate":
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = calibrate_probes.main([P, str(a.repo), base_sha])
            (w / "calibration.json").write_text(buf.getvalue())
            print(buf.getvalue().split("{", 1)[0])
            return rc
        if stage == "conditions":
            return conditions.main([P, str(a.repo), base_sha, str(conds)])
        if stage == "run":
            n = len(pr["tasks"]) * len(pr["order"]) * pr["replicates"]
            cap = pr.get("budget", {}).get("max_agent_runs")
            if cap is not None and n > cap:
                print(f"plan needs {n} agent runs > budget.max_agent_runs {cap}", file=sys.stderr)
                return 1
            return run.main([P, str(conds), str(runs), "--only-missing"])
        if stage == "leaks":
            return leak_audit.main([P, str(runs), "--out", str(leaks)])
        if stage == "blind":
            return blind.main([P, str(runs), str(blinded), str(key)])
        if stage == "judge":
            return judge.main([P, str(blinded), str(judge_out)])
        return score.main([P, str(key), str(judge_out), str(leaks), str(conds / "manifest.json"), str(w / "report")])

    sp = w / "state.json"
    state = json.loads(sp.read_text()) if sp.exists() else {"prereg_sha": sha256_file(a.prereg), "base": base_sha,
                                                            "pinned": pinned, "done": {}}
    if state["prereg_sha"] != sha256_file(a.prereg) or state["base"] != base_sha or state.get("pinned", {}) != pinned:
        print("prereg or base commit changed since this experiment started — start a new WORKDIR", file=sys.stderr)
        return 1
    for stage in STAGES:
        if stage in state["done"]:
            if tree_hash(outputs[stage]) != state["done"][stage]:
                print(f"outputs of finished stage '{stage}' were modified — experiment invalid", file=sys.stderr)
                return 1
            continue
        print(f"== {stage}", flush=True)
        if stage == "blind" and blinded.exists():
            import shutil
            shutil.rmtree(blinded)  # a half-finished blind is regenerated, never reused
        rc = do(stage)
        if rc != 0:
            print(f"stage '{stage}' failed (exit {rc}); fix the cause and re-run to resume", file=sys.stderr)
            return rc
        state["done"][stage] = tree_hash(outputs[stage])
        dump(state, sp)
        if stage == a.until:
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
