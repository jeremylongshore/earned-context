#!/usr/bin/env python3
"""Gate for task-miner output: probes must PASS on BASE (which contains the
real solution) and FAIL on BASE + setup_patch (the task's starting point).
A probe that passes on both measures nothing; one that fails on both is broken.

usage: calibrate_probes.py PREREG REPO BASE_REF [--min-solved 1.0] [--max-unsolved 0.5]
"""
from __future__ import annotations

import argparse
import json
import shlex
import shutil
import tempfile
from pathlib import Path

from common import PreregError, load_prereg
from conditions import snapshot
from run import parse_probe, sh


def probe_on(files: dict[str, bytes], task: dict, patch: str | None) -> dict:
    with tempfile.TemporaryDirectory() as td:
        work = Path(td) / "w"
        for p, b in files.items():
            (work / p).parent.mkdir(parents=True, exist_ok=True)
            (work / p).write_bytes(b)
        if patch:
            ap = sh(f"git apply --whitespace=nowarn {shlex.quote(str(Path(patch).resolve()))}", work)
            if ap.returncode != 0:
                return {"error": f"setup_patch does not apply: {ap.stderr[:200]}", "frac": None}
        if task.get("build_cmd"):
            sh(task["build_cmd"], work, timeout=900)
        env = {"PROBE_DIR": str(Path(task["probe_dir"]).resolve())} if task.get("probe_dir") else {}
        res = parse_probe(sh(task["probe_cmd"], work, env, timeout=900))
        shutil.rmtree(work, ignore_errors=True)
        return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("prereg", type=Path)
    ap.add_argument("repo", type=Path)
    ap.add_argument("base")
    ap.add_argument("--min-solved", type=float, default=1.0)
    ap.add_argument("--max-unsolved", type=float, default=0.5)
    ap.add_argument("--allow-unlocked", action="store_true", help="for task-miner iteration before lock")
    a = ap.parse_args(argv)
    try:
        pr = load_prereg(a.prereg, require_lock=not a.allow_unlocked)
    except PreregError as e:
        print(f"PREREG ERROR: {e}")
        return 1
    bases = [a.base] + sorted({c["base"] for c in pr["conditions"].values() if c.get("base")})
    ok, report = True, {}
    for b in bases:
        files = snapshot(a.repo, b)
        for t in pr["tasks"]:
            ok &= check_task(files, t, f"{t['id']}@{b}", a, report)
    print(json.dumps(report, indent=2))
    return 0 if ok else 1


def check_task(files, t, label, a, report) -> bool:
    solved = probe_on(files, t, None)
    unsolved = probe_on(files, t, t.get("setup_patch")) if t.get("setup_patch") else {"frac": None}
    errs = []
    if not t.get("setup_patch"):
        errs.append("task has no setup_patch: the agent would start from the solved state")
    if solved.get("frac") is None or solved["frac"] < a.min_solved:
        errs.append(f"probes pass only {solved.get('frac')} on BASE (solution); need >= {a.min_solved}")
    if unsolved.get("error"):
        errs.append(unsolved["error"])
    elif unsolved.get("frac") is not None and unsolved["frac"] > a.max_unsolved:
        errs.append(f"probes pass {unsolved['frac']} on the unsolved start; need <= {a.max_unsolved}")
    report[label] = {"solved": solved, "unsolved": unsolved, "errors": errs}
    print(f"{label}: solved={solved.get('frac')} unsolved={unsolved.get('frac')} "
          + ("OK" if not errs else "FAIL: " + "; ".join(errs)))
    return not errs


if __name__ == "__main__":
    raise SystemExit(main())
