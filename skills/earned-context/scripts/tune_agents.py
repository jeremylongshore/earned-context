#!/usr/bin/env python3
"""Measure each subagent across a model x effort grid on its own gate, pick
the cheapest setting within `margin` of the best pass rate, and write it to
evals/agents/settings.json AND the agent's frontmatter (CI checks they match).

usage: tune_agents.py PLUGIN_ROOT AGENT [--grid fable:medium,sonnet:low,...] [--reps 1]
                      [--margin 0.1] [--cmd TEMPLATE] [--dry-run]

Cases: PLUGIN_ROOT/evals/agents/AGENT/cases/<case>/
  case.json  {"prompt": "...", "gate": "<shell cmd>"}   # gate prints "passed/total"
  fixture/   copied to a temp workdir; agent and gate both run there.
Optional case.json setup runs instead of the default single-commit git init.
Placeholders: {workdir} {case} {scripts}; gate also gets {output}, the agent JSON.
Setup and gate are trusted local shell commands, not agent-generated instructions.
Frontmatter effort is configuration, not verified runtime evidence. The default
measurement command passes --effort explicitly; JSON currently does not confirm
that an effort value was inherited from agent frontmatter.
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import shlex
import shutil
import tempfile
import time
from pathlib import Path

from common import dump
from run import parse_probe, sh

MODEL_RANK = {"haiku": 0, "sonnet": 1, "opus": 2, "fable": 3}
EFFORT_RANK = {"low": 0, "medium": 1, "high": 2, "xhigh": 3, "max": 4}
DEFAULT_GRID = "haiku:medium,sonnet:low,sonnet:medium,opus:medium,fable:low,fable:medium,fable:high"
DEFAULT_CMD = ("claude -p --plugin-dir {root} --agent {agent} --model {model} --effort {effort} "
               "--setting-sources project --strict-mcp-config --output-format json "
               "--permission-mode bypassPermissions")


def fill_in(template: str, values: dict) -> str:
    """Replace only known {placeholders}; leave other braces (e.g. JSON in prompts) alone."""
    for k, v in values.items():
        template = template.replace("{" + k + "}", str(v))
    return template


def cost_rank(cell: str) -> tuple[int, int]:
    m, e = cell.split(":")
    return MODEL_RANK.get(m, 99), EFFORT_RANK.get(e, 99)


def run_case(root: Path, agent: str, case: Path, model: str, effort: str, cmd_t: str,
             keep: Path | None = None) -> dict:
    root = root.resolve()  # the command runs in another cwd; '.' still means the plugin root
    spec = json.loads((case / "case.json").read_text())
    with tempfile.TemporaryDirectory() as td:
        work = Path(td) / "w"
        shutil.copytree(case / "fixture", work) if (case / "fixture").exists() else work.mkdir()
        fill = {"workdir": str(work), "case": str(case.resolve()),
                "scripts": str((root / "skills/earned-context/scripts").resolve()),
                "output": str(Path(td) / "agent-output.json")}
        shell_fill = {k: shlex.quote(v) for k, v in fill.items()}
        setup = spec.get("setup")
        init = sh(fill_in(setup, shell_fill) if setup else
                  "git init -q -b main && git add -A && git -c user.name=x -c user.email=x@x commit --allow-empty -qm init",
                  work, timeout=300)
        if init.returncode:
            raise RuntimeError(f"case {case.name} setup failed (exit {init.returncode}); agent not started")
        t0 = time.time()
        res = sh(cmd_t.format(root=root, agent=agent, model=model, effort=effort), work,
                 stdin=fill_in(spec["prompt"], fill), timeout=3600)
        secs = time.time() - t0
        cost = None
        try:
            cost = json.loads(res.stdout).get("total_cost_usd")
        except (json.JSONDecodeError, AttributeError):
            pass
        Path(fill["output"]).write_text(res.stdout)
        gate = sh(fill_in(spec["gate"], shell_fill), work, timeout=1800)
        g = parse_probe(gate)
        if res.returncode:
            g["frac"] = 0.0
        if keep:
            dest = keep / f"{model}-{effort}" / f"{case.name}-{time.time_ns()}"
            shutil.copytree(td, dest, symlinks=True, ignore=shutil.ignore_patterns(".git"))
            (dest / "gate.log").write_text(gate.stdout + gate.stderr)
            (dest / "agent.out").write_text(res.stdout + res.stderr)
        return {"case": case.name, "frac": g["frac"], "seconds": round(secs, 1), "cost_usd": cost,
                "agent_exit": res.returncode, "gate_exit": gate.returncode}


def set_frontmatter(md: Path, model: str, effort: str) -> None:
    text = md.read_text()
    text = re.sub(r"^model:.*$", f"model: {model}", text, count=1, flags=re.M)
    text = re.sub(r"^effort:.*$", f"effort: {effort}", text, count=1, flags=re.M)
    md.write_text(text)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("agent")
    ap.add_argument("--grid", default=DEFAULT_GRID)
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--margin", type=float, default=0.1)
    ap.add_argument("--cmd", default=DEFAULT_CMD)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--keep", type=Path, help="copy each run's workdir, agent output and gate log here")
    a = ap.parse_args(argv)
    cases = sorted(p for p in (a.root / "evals/agents" / a.agent / "cases").glob("*") if (p / "case.json").exists())
    if not cases:
        print(f"no cases for {a.agent}; add evals/agents/{a.agent}/cases/<case>/case.json")
        return 1
    grid = sorted(a.grid.split(","), key=cost_rank)
    results = {}
    for cell in grid:
        m, e = cell.split(":")
        rows = [run_case(a.root, a.agent, c, m, e, a.cmd, a.keep) for c in cases for _ in range(a.reps)]
        results[cell] = {"pass_rate": sum(r["frac"] for r in rows) / len(rows), "rows": rows}
        print(f"{cell}: pass_rate={results[cell]['pass_rate']:.2f}", flush=True)
    best = max(r["pass_rate"] for r in results.values())
    winner = next(c for c in grid if results[c]["pass_rate"] >= best - a.margin)  # grid is cheapest-first
    m, e = winner.split(":")
    out = a.root / "evals/agents" / a.agent / "results.json"
    dump({"grid": results, "winner": winner, "margin": a.margin, "best": best,
          "runtime_evidence": {"frontmatter_effort": "unverified",
                               "explicit_effort_argument": "--effort {effort}" in a.cmd}}, out)
    print("Frontmatter effort: unverified; default runner passes --effort explicitly.")
    print(f"winner {winner} (best {best:.2f}, margin {a.margin})")
    if not a.dry_run:
        sp = a.root / "evals/agents/settings.json"
        settings = json.loads(sp.read_text())
        settings[a.agent] = {"model": m, "effort": e, "source": f"measured {datetime.date.today()} ({out.name})"}
        sp.write_text(json.dumps(settings, indent=2) + "\n")
        set_frontmatter(a.root / "agents" / f"{a.agent}.md", m, e)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
