#!/usr/bin/env python3
"""CI lint that keeps agent-facing text from growing back.

Checks (config: REPO/.earned-context.json):
  budget     per-file and total byte caps for agent-facing text
  dangling   backticked repo paths that no longer exist (stale docs)
  enforceable  modal rules ("never X", "always use Y") that look mechanically
               checkable; they belong in a lint/test. Suppress a line with
               `<!-- judgment -->` if it is genuinely a judgment call.

usage: agent_text_lint.py REPO
.earned-context.json example:
  {"budgets": {"AGENTS.md": 1500, "CLAUDE.md": 1500, "__total__": 6000},
   "globs": ["AGENTS.md", "CLAUDE.md", "**/SKILL.md", ".cursor/rules/**"],
   "enforceable": "error"}          # or "warn" / "off"
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from inventory import BACKTICK, DEFAULT_GLOBS, classify, split_claims, tracked_files
from common import matches

PATHLIKE = re.compile(r"^[\w.\-]+(/[\w.\-]+)+/?$")


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    repo = Path(argv[0])
    cfg_path = repo / ".earned-context.json"
    cfg = json.loads(cfg_path.read_text()) if cfg_path.exists() else {}
    budgets = cfg.get("budgets", {})
    mode = cfg.get("enforceable", "warn")
    files = tracked_files(repo)
    fileset = set(files) | {str(p) for f in files for p in Path(f).parents if str(p) != "."}
    top = {f.split("/", 1)[0] for f in files}
    docs = [f for f in files if matches(f, cfg.get("globs", DEFAULT_GLOBS)) and Path(f).suffix in {".md", ".mdc", ""}]

    errors, warns, total = [], [], 0
    for f in docs:
        text = (repo / f).read_text(errors="ignore")
        size = len(text.encode())
        total += size
        if f in budgets and size > budgets[f]:
            errors.append(f"{f}: {size} bytes > budget {budgets[f]}")
        lines = text.splitlines()
        for n, line in enumerate(lines, 1):
            for tok in BACKTICK.findall(line):
                t = tok.strip().rstrip("/")
                # Only paths rooted in an existing top-level dir: `src/gone.py` is stale,
                # `out/report.md` (generated) and `passed/total` (prose) are not.
                if PATHLIKE.match(t) and t.split("/", 1)[0] in top and not any(ch in t for ch in "*{}<> ") \
                        and t not in fileset \
                        and not (repo / f).parent.joinpath(t).exists() and not (repo / t).exists():
                    errors.append(f"{f}:{n}: dangling path `{t}`")
        if mode != "off":
            for n, claim in split_claims(text):
                if "<!-- judgment -->" in lines[n - 1]:
                    continue
                if classify(claim, "") == "enforceable":
                    msg = f"{f}:{n}: looks mechanically enforceable — move to a lint/test: {claim[:90]}"
                    (errors if mode == "error" else warns).append(msg)
    if "__total__" in budgets and total > budgets["__total__"]:
        errors.append(f"total agent-facing text {total} bytes > budget {budgets['__total__']}")
    for w in warns:
        print("warn:", w)
    for e in errors:
        print("error:", e)
    print(f"{len(docs)} files, {total} bytes, {len(errors)} errors, {len(warns)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
