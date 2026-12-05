#!/usr/bin/env python3
"""Run every (task x condition x replicate) in a fresh, isolated, history-free
workdir, in shuffled order. Captures transcript, diff, build log and hidden
probe results per run.

usage: run.py PREREG CONDITIONS_DIR RUNS_DIR [--only-missing]

Per run (RUNS_DIR/<run_id>/):
  meta.json         condition/task/replicate  (the unblinding key — never shown to the judge)
  transcript.jsonl  agent stdout (Claude Code: --output-format stream-json --verbose)
  diff.patch        everything the agent changed
  build.log         output of task.build_cmd (optional)
  probe.json        {"passed": n, "total": m, "frac": f} from task.probe_cmd
"""
from __future__ import annotations

import json
import os
import random
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import PreregError, dump, load_prereg

GIT_ENV = {"GIT_AUTHOR_NAME": "x", "GIT_AUTHOR_EMAIL": "x@x", "GIT_COMMITTER_NAME": "x",
           "GIT_COMMITTER_EMAIL": "x@x", "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
           "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z"}
PROBE_RE = re.compile(r"(\d+)\s*/\s*(\d+)")
PREFLIGHT_PROMPT = "Reply with exactly OK. Do not use tools or change files."


def agent_preflight(pr: dict, conds: Path) -> None:
    """Check the exact agent command/environment before creating experiment runs."""
    agent = pr["agent"]
    with tempfile.TemporaryDirectory(prefix="earned-context-preflight-") as td:
        work = Path(td) / "work"
        shutil.copytree(conds / pr["order"][0], work)
        cmd = agent["cmd"].format(model=agent.get("model", ""), prompt=shlex.quote(PREFLIGHT_PROMPT))
        try:
            result = sh(cmd, work, agent.get("env"), min(agent.get("timeout_s", 1800), 60),
                        None if "{prompt}" in agent["cmd"] else PREFLIGHT_PROMPT)
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise RuntimeError("Agent preflight failed before experiment runs: command unavailable or timed out.") from exc
        error = result.returncode != 0
        try:
            error = error or json.loads(result.stdout).get("is_error", False)
        except (ValueError, AttributeError):
            pass  # stream-json and custom command output need not be one JSON object
        if error:
            raise RuntimeError(
                "Agent preflight failed with the configured command/environment before experiment runs. "
                "Check authentication: an empty CLAUDE_CONFIG_DIR or CURSOR_CONFIG_DIR does not inherit "
                "your normal login. Supply provider credentials through the environment, or retain "
                "authenticated config with the host's settings/MCP isolation. "
                "No credential/output values are echoed."
            )


def sh(cmd, cwd, env=None, timeout=None, stdin=None):
    return subprocess.run(cmd, cwd=cwd, env={**os.environ, **(env or {})}, shell=isinstance(cmd, str),
                          capture_output=True, text=True, timeout=timeout, input=stdin)


def parse_probe(proc) -> dict:
    hits = PROBE_RE.findall(proc.stdout + proc.stderr)
    if hits:
        p, t = map(int, hits[-1])
        return {"passed": p, "total": t, "frac": p / t if t else 0.0, "exit": proc.returncode}
    ok = proc.returncode == 0
    return {"passed": int(ok), "total": 1, "frac": float(ok), "exit": proc.returncode}


def one_run(pr, task, cond, rep, cond_dir: Path, run_dir: Path, scratch: Path) -> None:
    work = scratch / secrets.token_hex(6)
    shutil.copytree(cond_dir, work)
    if task.get("setup_patch"):
        ap = sh(f"git apply --whitespace=nowarn {shlex.quote(str(Path(task['setup_patch']).resolve()))}", work)
        if ap.returncode != 0:
            raise RuntimeError(f"setup_patch failed for {task['id']}: {ap.stderr[:300]}")
    sh("git init -q -b main && git add -A && git commit -qm init", work, GIT_ENV)
    agent = pr["agent"]
    prompt = Path(task["prompt_file"]).read_text()
    cmd = agent["cmd"].format(model=agent.get("model", ""), prompt=shlex.quote(prompt))
    stdin = None if "{prompt}" in agent["cmd"] else prompt
    try:
        res = sh(cmd, work, agent.get("env"), agent.get("timeout_s", 1800), stdin)
        out, err = res.stdout, res.stderr
    except subprocess.TimeoutExpired as e:
        raw = e.stdout or ""
        out, err = raw.decode(errors="ignore") if isinstance(raw, bytes) else raw, "TIMEOUT"
    (run_dir / "transcript.jsonl").write_text(out)
    (run_dir / "agent.stderr").write_text(err or "")
    sh("git add -A", work, GIT_ENV)
    (run_dir / "diff.patch").write_text(sh("git diff --cached --no-color HEAD", work).stdout)
    if task.get("build_cmd"):
        b = sh(task["build_cmd"], work, timeout=900)
        (run_dir / "build.log").write_text((b.stdout + b.stderr)[-20000:].replace(str(work), "<WORK>"))
    probe_env = {"PROBE_DIR": str(Path(task["probe_dir"]).resolve())} if task.get("probe_dir") else {}
    pr_proc = sh(task["probe_cmd"], work, probe_env, timeout=900)
    dump(parse_probe(pr_proc), run_dir / "probe.json")
    (run_dir / "probe.log").write_text((pr_proc.stdout + pr_proc.stderr)[-20000:])
    dump({"condition": cond, "task": task["id"], "replicate": rep, "workdir": str(work)}, run_dir / "meta.json")
    shutil.rmtree(work, ignore_errors=True)


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        pr = load_prereg(Path(argv[0]))
    except PreregError as e:
        print(f"PREREG ERROR: {e}", file=sys.stderr)
        return 1
    return execute(pr, Path(argv[1]), Path(argv[2]), "--only-missing" in argv)


def execute(pr: dict, conds: Path, runs: Path, only_missing: bool = False) -> int:
    """Run a loaded plan; production CLI always verifies its lock first."""
    done = set()
    if only_missing and runs.exists():
        for m in runs.glob("*/meta.json"):
            d = json.loads(m.read_text())
            done.add((d["task"], d["condition"], d["replicate"]))
    plan = [(t, c, r) for t in pr["tasks"] for c in pr["order"] for r in range(pr["replicates"])
            if (t["id"], c, r) not in done]
    if plan:
        try:
            agent_preflight(pr, conds)
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    random.SystemRandom().shuffle(plan)  # interleave conditions so drift/rate limits hit all equally
    scratch = Path(tempfile.mkdtemp(prefix="w"))

    def job(item):
        i, (t, c, r) = item
        rd = runs / secrets.token_hex(4)
        rd.mkdir(parents=True)
        print(f"[{i}/{len(plan)}] run {rd.name}", flush=True)
        try:
            one_run(pr, t, c, r, conds / c, rd, scratch)
        except Exception:
            shutil.rmtree(rd, ignore_errors=True)  # no meta.json -> retried by --only-missing
            raise

    with ThreadPoolExecutor(max_workers=pr.get("agent", {}).get("parallel", 1)) as ex:
        failures = [f.exception() for f in [ex.submit(job, it) for it in enumerate(plan, 1)] if f.exception()]
    shutil.rmtree(scratch, ignore_errors=True)
    for e in failures:
        print(f"run failed: {e}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
