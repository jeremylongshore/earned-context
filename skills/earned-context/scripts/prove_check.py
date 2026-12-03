#!/usr/bin/env python3
"""Gate for enforcer output: a check counts only if it PASSES on the clean
tree and FAILS once a violation patch is applied — and the patch doesn't
cheat by editing the check itself.

usage: prove_check.py --repo R --check "CMD" --violation PATCH [--protect PATH ...] [--timeout S]
Prints JSON; exit 0 only when proven.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from common import matches

# A violation must change code, never the machinery that defines or runs the check.
DEFAULT_PROTECT = [".github/**", ".gitlab-ci.yml", ".pre-commit-config.yaml", ".eslintrc*", "eslint.config.*",
                   "ruff.toml", ".ruff.toml", "pyproject.toml", "setup.cfg", "tox.ini", "package.json",
                   "tsconfig*.json", "Makefile", ".golangci.*", "clippy.toml", ".earned-context.json"]


def patch_paths(patch: str) -> list[str]:
    return sorted(set(re.findall(r"^\+\+\+ b/(\S+)", patch, re.M)) | set(re.findall(r"^--- a/(\S+)", patch, re.M)))


def run(cmd: str, cwd: Path, timeout: int) -> int:
    try:
        return subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, timeout=timeout).returncode
    except subprocess.TimeoutExpired:
        return 124


def prove(repo: Path, check: str, patch: str, protect: list[str], timeout: int = 600) -> dict:
    res = {"check": check, "clean_exit": None, "violated_exit": None, "proven": False, "reason": ""}
    paths = patch_paths(patch)
    if not paths:
        res["reason"] = "violation patch is empty"
        return res
    touched = [p for p in paths if matches(p, DEFAULT_PROTECT + protect)]
    if touched:
        res["reason"] = f"violation patch edits protected check files: {touched}"
        return res
    with tempfile.TemporaryDirectory() as td:
        clean = Path(td) / "clean"
        shutil.copytree(repo, clean, ignore=shutil.ignore_patterns("node_modules", ".venv", "__pycache__"),
                        symlinks=True)
        res["clean_exit"] = run(check, clean, timeout)
        if res["clean_exit"] != 0:
            res["reason"] = "check fails on the clean tree"
            return res
        ap = subprocess.run(["git", "apply", "--whitespace=nowarn", "-"], cwd=clean, input=patch.encode(),
                            capture_output=True)
        if ap.returncode != 0:
            res["reason"] = f"violation patch does not apply: {ap.stderr.decode()[:200]}"
            return res
        res["violated_exit"] = run(check, clean, timeout)
        if res["violated_exit"] == 0:
            res["reason"] = "check still passes with the violation applied"
            return res
        if res["violated_exit"] == 124:
            res["reason"] = "check timed out on the violation (not a real failure)"
            return res
    res["proven"] = True
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", type=Path, required=True)
    ap.add_argument("--check", required=True)
    ap.add_argument("--violation", type=Path, required=True)
    ap.add_argument("--protect", nargs="*", default=[])
    ap.add_argument("--timeout", type=int, default=600)
    a = ap.parse_args(argv)
    res = prove(a.repo, a.check, a.violation.read_text(), a.protect, a.timeout)
    print(json.dumps(res, indent=2))
    return 0 if res["proven"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
