#!/usr/bin/env python3
"""Find real past changes to use as ablation tasks, and emit setup patches.

usage:
  mine_tasks.py list REPO --base REF [--limit N]
      Candidate commits on BASE's first-parent history: 10-400 changed code
      lines, touches tests, not docs-only. JSON to stdout.
  mine_tasks.py emit REPO SHA --base REF --out PATCH
      Writes a patch that, applied to BASE, removes SHA's change (code AND the
      tests it added, which would leak the answer). Agent-facing text is never
      touched. Fails if it doesn't apply cleanly to BASE.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from common import matches
from inventory import DEFAULT_GLOBS

TEST_RE = re.compile(r"(^|/)(tests?|__tests__|spec|specs)/|[._-](test|spec)\.\w+$|(^|/)test_[^/]+$")
DOC_EXT = {".md", ".mdc", ".rst", ".txt"}


def git(repo: Path, *args: str, input: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, input=input)


def is_doc(path: str) -> bool:
    return matches(path, DEFAULT_GLOBS) or Path(path).suffix in DOC_EXT


def candidates(repo: Path, base: str, limit: int) -> list[dict]:
    out = git(repo, "log", base, "--first-parent", "-m", "--numstat", f"-n{limit}",
              "--format=@@%H%x09%s").stdout.decode(errors="ignore")
    res, cur = [], None
    for line in out.splitlines():
        if line.startswith("@@"):
            sha, _, subj = line[2:].partition("\t")
            cur = {"sha": sha, "subject": subj, "code_lines": 0, "test_lines": 0, "doc_lines": 0, "files": []}
            res.append(cur)
        elif cur and line.strip():
            parts = line.split("\t")
            if len(parts) != 3:
                continue
            a, d, path = parts
            n = (int(a) if a.isdigit() else 0) + (int(d) if d.isdigit() else 0)
            if path in cur["files"]:
                continue
            cur["files"].append(path)
            key = "doc_lines" if is_doc(path) else "test_lines" if TEST_RE.search(path) else "code_lines"
            cur[key] += n
    keep = [c for c in res if 10 <= c["code_lines"] <= 400 and c["test_lines"] > 0]
    for c in keep:
        c["dirs"] = sorted({str(Path(f).parent) for f in c["files"]})
    return keep


def emit(repo: Path, sha: str, base: str) -> str:
    files = git(repo, "diff", "--name-only", f"{sha}^", sha).stdout.decode().split()
    paths = [f for f in files if not is_doc(f)]
    if not paths:
        raise ValueError("change touches only docs")
    patch = git(repo, "diff", "--binary", sha, f"{sha}^", "--", *paths).stdout
    raw = git(repo, "archive", "--format=tar", base).stdout
    with tempfile.TemporaryDirectory() as td:
        tarfile.open(fileobj=io.BytesIO(raw)).extractall(td, filter="data")
        chk = subprocess.run(["git", "apply", "--check", "-"], cwd=td, input=patch, capture_output=True)
        if chk.returncode != 0:
            raise ValueError(f"does not apply to {base}: {chk.stderr.decode()[:300]}")
    return patch.decode(errors="surrogateescape")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["list", "emit"])
    ap.add_argument("repo", type=Path)
    ap.add_argument("sha", nargs="?")
    ap.add_argument("--base", required=True)
    ap.add_argument("--limit", type=int, default=300)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "list":
        print(json.dumps(candidates(a.repo, a.base, a.limit), indent=2))
        return 0
    if not a.sha or not a.out:
        print("emit needs SHA and --out", file=sys.stderr)
        return 2
    try:
        a.out.write_text(emit(a.repo, a.sha, a.base), errors="surrogateescape")
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
