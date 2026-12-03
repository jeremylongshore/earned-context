#!/usr/bin/env python3
"""Blind runs for grading. Copies only diff.patch, build.log and probe.json
into OUT/<random id>/, after stripping SHAs, branch names, condition labels,
workdir paths, agent notes, and any hunks touching text-under-test files
(an agent editing AGENTS.md would otherwise reveal its condition).
Writes the unblinding key to KEY (keep it away from the judge).

usage: blind.py PREREG RUNS_DIR OUT_DIR KEY_JSON
"""
from __future__ import annotations

import json
import re
import secrets
import sys
from pathlib import Path

from common import PreregError, dump, load_prereg, matches

SHA = re.compile(r"\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b")  # hex with letters+digits
INDEX = re.compile(r"^index [0-9a-f]+\.\.[0-9a-f]+.*$", re.M)
NOTE_FILES = re.compile(r"(^|/)(NOTES?|SCRATCH|TODO|PLAN|agent[-_]notes?)(\.\w+)?$", re.I)


def split_files(patch: str) -> list[tuple[str, str]]:
    parts = re.split(r"(?=^diff --git )", patch, flags=re.M)
    out = []
    for p in parts:
        m = re.match(r"diff --git a/(\S+) b/(\S+)", p)
        if m:
            out.append((m.group(2), p))
    return out


def scrub(text: str, labels: list[str], workdir: str) -> str:
    if workdir:
        text = text.replace(workdir, "<WORK>")
    text = INDEX.sub("index <redacted>", text)
    text = SHA.sub("<sha>", text)
    text = re.sub(r"\b(branch|worktree)( name)?[ :=]+[\w./-]+", r"\1 <redacted>", text, flags=re.I)
    for lab in labels:
        text = re.sub(rf"\b(cond(ition)?[-_ ]?){re.escape(lab)}\b", "<redacted>", text, flags=re.I)
    return text


def blind_patch(patch: str, tut: list[str]) -> tuple[str, list[str]]:
    kept, dropped = [], []
    for path, body in split_files(patch):
        if matches(path, tut) or NOTE_FILES.search(path):
            dropped.append(path)
        else:
            kept.append(body)
    return "".join(kept), dropped


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 4:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        pr = load_prereg(Path(argv[0]))
    except PreregError as e:
        print(f"PREREG ERROR: {e}", file=sys.stderr)
        return 1
    return prepare(pr, Path(argv[1]), Path(argv[2]), Path(argv[3]))


def prepare(pr: dict, runs: Path, out: Path, key_path: Path) -> int:
    if key_path.resolve().is_relative_to(out.resolve()):
        print("KEY must live outside the blinded dir", file=sys.stderr)
        return 1
    labels = list(pr["conditions"])
    key = {}
    metas = sorted(runs.glob("*/meta.json"))
    ids = [secrets.token_hex(5) for _ in metas]
    for m, bid in zip(metas, ids):
        rd, meta = m.parent, json.loads(m.read_text())
        dest = out / bid
        dest.mkdir(parents=True)
        patch, dropped = blind_patch((rd / "diff.patch").read_text(errors="ignore"), pr["text_under_test"])
        (dest / "diff.patch").write_text(scrub(patch, labels, meta.get("workdir", "")))
        if (rd / "build.log").exists():
            (dest / "build.log").write_text(scrub((rd / "build.log").read_text(errors="ignore"), labels, meta.get("workdir", "")))
        task = next(t for t in pr["tasks"] if t["id"] == meta["task"])
        (dest / "task.md").write_text(Path(task["prompt_file"]).read_text())
        key[bid] = {**meta, "run": rd.name, "dropped_from_diff": dropped,
                    "probe": json.loads((rd / "probe.json").read_text())}
    dump(key, key_path)
    print(f"blinded {len(key)} runs -> {out}; key -> {key_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
