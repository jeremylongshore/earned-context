#!/usr/bin/env python3
"""Audit run transcripts: which text-under-test files were actually OPENED
(Read/Grep/Glob/Bash/Skill), vs merely present or auto-loaded; and any leak:
reads outside the workdir, of the hidden probe dir, of git history, or
differing non-text context (skills/tools/MCP) between conditions.

usage: leak_audit.py PREREG RUNS_DIR [--out leak_audit.json]
Exit 1 if any leak is found.
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from common import PreregError, dump, load_prereg, matches

AUTO_LOADED = {"CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md"}
CURSOR_AUTO_LOADED = {"AGENTS.md", ".cursorrules", ".cursor/rules/**"}
PATH_TOKEN = re.compile(r"(?:(?<=\s)|^|(?<=['\"=]))((?:\.{0,2}/)?[\w.\-]+(?:/[\w.\-*]+)*\.(?:md|mdc|txt))\b")
FILE_KEYS = ("file_path", "path", "notebook_path", "pattern", "glob")
HISTORY = re.compile(r"\bgit\s+(log|show|reflog|checkout|restore|stash|cat-file|rev-list|blame)\b")


def tool_uses(transcript: Path):
    for line in transcript.read_text(errors="ignore").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "system" and ev.get("subtype") == "init":
            yield "__init__", ev
        # Cursor emits tool_call events, not Claude's assistant content blocks.
        # Accept the current protobuf oneof and the older direct-key JSON shape.
        if ev.get("type") == "tool_call" and ev.get("subtype") == "started":
            call = ev.get("tool_call") or {}
            tool = call.get("tool") or {}
            kind, value = tool.get("case"), tool.get("value") or {}
            names = {"readToolCall": "Read", "grepToolCall": "Grep",
                     "globToolCall": "Glob", "shellToolCall": "Bash",
                     "lsToolCall": "Glob", "semSearchToolCall": "Grep"}
            if not kind:
                kind = next((k for k in names if k in call), None)
                value = call.get(kind) or {}
            if kind in names:
                args = dict(value.get("args") or {})
                if "globPattern" in args and "glob" not in args:
                    args["glob"] = args.pop("globPattern")
                yield names[kind], args
        msg = ev.get("message") or {}
        content = msg.get("content") if isinstance(msg, dict) else None
        for block in content if isinstance(content, list) else []:
            if block.get("type") == "tool_use":
                yield block.get("name", ""), block.get("input") or {}


def touched_paths(name: str, inp: dict) -> list[str]:
    paths = [str(inp[k]) for k in FILE_KEYS if inp.get(k)]
    if name == "Bash":
        paths += PATH_TOKEN.findall(inp.get("command", ""))
    if name == "Skill" and inp.get("skill"):
        paths.append(f"skill:{inp['skill']}")
    return paths


def norm(p: str, workdir: str) -> str:
    if workdir and p.startswith(workdir):
        p = p[len(workdir):]
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/")


def audit_run(run_dir: Path, tut: list[str], probe_dirs: list[str]) -> dict:
    meta = json.loads((run_dir / "meta.json").read_text())
    work = meta.get("workdir", "")
    opened, leaks, context = set(), [], {}
    for name, inp in tool_uses(run_dir / "transcript.jsonl"):
        if name == "__init__":
            context = {k: sorted(map(str, inp.get(k) or [])) for k in ("tools", "mcp_servers", "skills",
                                                                        "slash_commands", "plugins", "agents")}
            continue
        if name == "Bash" and HISTORY.search(inp.get("command", "")):
            leaks.append(f"git-history access: {inp['command'][:120]}")
        for raw in touched_paths(name, inp):
            if raw.startswith("skill:"):
                opened.add(raw)
                continue
            if any(pd and pd in raw for pd in probe_dirs):
                leaks.append(f"probe dir accessed: {raw}")
            if raw.startswith("/") and work and not raw.startswith(work) and not raw.startswith(("/tmp", "/dev")):
                leaks.append(f"outside workdir: {raw}")
            p = norm(raw, work)
            if matches(p, tut):
                opened.add(p)
    return {"run": run_dir.name, **meta, "opened": sorted(opened), "leaks": leaks, "context": context}


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        pr = load_prereg(Path(argv[0]))
    except PreregError as e:
        print(f"PREREG ERROR: {e}", file=sys.stderr)
        return 1
    runs = Path(argv[1])
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else runs.parent / "leak_audit.json"
    return review(pr, runs, out)


def review(pr: dict, runs: Path, out: Path) -> int:
    tut = pr["text_under_test"]
    probe_dirs = [str(Path(t["probe_dir"]).resolve()) for t in pr["tasks"] if t.get("probe_dir")]
    results = [audit_run(m.parent, tut, probe_dirs) for m in sorted(runs.glob("*/meta.json"))]

    # Session context must be identical within a condition, and identical across conditions
    # except for skills/slash commands (repo skills are themselves text under test).
    within, across = defaultdict(set), set()
    for r in results:
        within[r["condition"]].add(json.dumps(r["context"], sort_keys=True))
        across.add(json.dumps({k: v for k, v in r["context"].items()
                               if k not in ("skills", "slash_commands")}, sort_keys=True))
    contamination = any(len(s) > 1 for s in within.values()) or len(across) > 1
    opened_any = defaultdict(lambda: defaultdict(int))
    for r in results:
        for f in r["opened"]:
            opened_any[r["condition"]][f] += 1
    report = {
        "runs": results,
        "context_differs_between_runs": contamination,
        "open_counts": {c: dict(v) for c, v in opened_any.items()},
        "auto_loaded_note": sorted(CURSOR_AUTO_LOADED if pr.get("agent", {}).get("host") == "cursor" else AUTO_LOADED),
        "leak_count": sum(len(r["leaks"]) for r in results) + int(contamination),
    }
    dump(report, out)
    for r in results:
        for l in r["leaks"]:
            print(f"LEAK {r['run']}: {l}")
    if contamination:
        print("LEAK: session context (tools/skills/MCP/plugins) differs between runs — isolate config dir")
    print(f"{len(results)} runs audited, {report['leak_count']} leaks -> {out}")
    return 1 if report["leak_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
