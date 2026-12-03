#!/usr/bin/env python3
"""Gate for claim-auditor output.

usage: validate_claims.py INVENTORY VERDICTS REPO [--gold GOLD.json] [--files F ...]
With --gold ([{"path","line","verdict"}]) also prints "agreed/total" verdict
agreement (used by tune_agents.py as the claim-auditor score).
Checks: every inventory claim in scope gets exactly one verdict; verdict is
valid; `restates` carries file:line evidence that exists and shares an
identifier with the claim (within +-1 line); `enforceable` has a check_idea;
`judgment` has a why.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]{3,}")
TICK = re.compile(r"`([^`]+)`")
STOP = {"this", "that", "with", "from", "must", "never", "always", "should", "when", "only", "into",
        "have", "will", "your", "they", "then", "than", "uses", "used", "code", "file", "files"}


def identifiers(text: str) -> set[str]:
    ticks = {w for t in TICK.findall(text) for w in WORD.findall(t)}
    return {w.lower() for w in (ticks or set(WORD.findall(text)))} - STOP


def validate(inventory: dict, verdicts: list, repo: Path, files: list[str] | None) -> list[str]:
    errs = []
    scope = {(f["path"], c["line"]): c["text"] for f in inventory["files"]
             if not files or f["path"] in files for c in f["claims"]}
    seen = {}
    for i, v in enumerate(verdicts):
        k = (v.get("path"), v.get("line"))
        tag = f"#{i} {k[0]}:{k[1]}"
        if k not in scope:
            errs.append(f"{tag}: not an inventory claim in scope")
            continue
        if k in seen:
            # several claims can share a line; allow as many verdicts as claims on that line
            seen[k] += 1
            if seen[k] > sum(1 for kk in scope if kk == k):
                errs.append(f"{tag}: duplicate verdict")
        else:
            seen[k] = 1
        verdict = v.get("verdict")
        if verdict == "restates":
            m = re.fullmatch(r"(.+?):(\d+)", str(v.get("evidence", "")))
            if not m:
                errs.append(f"{tag}: restates needs evidence 'file:line'")
                continue
            ef, ln = repo / m.group(1), int(m.group(2))
            if not ef.is_file():
                errs.append(f"{tag}: evidence file {m.group(1)} missing")
                continue
            lines = ef.read_text(errors="ignore").splitlines()
            if not 1 <= ln <= len(lines):
                errs.append(f"{tag}: evidence line {ln} out of range")
                continue
            window = " ".join(lines[max(0, ln - 2):ln + 1]).lower()  # +-1 line
            if not any(w in window for w in identifiers(scope[k])):
                errs.append(f"{tag}: evidence {m.group(0)} shares no identifier with the claim")
        elif verdict == "enforceable":
            if not str(v.get("check_idea", "")).strip():
                errs.append(f"{tag}: enforceable needs check_idea")
        elif verdict == "judgment":
            if not str(v.get("why", "")).strip():
                errs.append(f"{tag}: judgment needs why")
        else:
            errs.append(f"{tag}: verdict must be restates|enforceable|judgment")
    for k in scope:
        if k not in seen:
            errs.append(f"{k[0]}:{k[1]}: no verdict")
    return errs


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    files, gold = None, None
    if "--gold" in argv:
        i = argv.index("--gold")
        gold = json.loads(Path(argv[i + 1]).read_text())
        argv = argv[:i] + argv[i + 2:]
    if "--files" in argv:
        files = argv[argv.index("--files") + 1:]
    inv = json.loads(Path(argv[0]).read_text())
    verdicts = json.loads(Path(argv[1]).read_text())
    errs = validate(inv, verdicts, Path(argv[2]), files)
    for e in errs:
        print("error:", e)
    print(f"{len(verdicts)} verdicts, {len(errs)} errors")
    if gold is not None:
        got = {(v.get("path"), v.get("line")): v.get("verdict") for v in verdicts}
        agreed = 0 if errs else sum(got.get((g["path"], g["line"])) == g["verdict"] for g in gold)
        print(f"agreement {agreed}/{len(gold)}")
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
