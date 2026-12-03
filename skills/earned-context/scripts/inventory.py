#!/usr/bin/env python3
"""Inventory agent-facing text: every file, its size, and each claim with a
heuristic class hint (restates | enforceable | judgment). Hints are a starting
point; the agent confirms each one.

usage: inventory.py REPO [--out inventory.json] [--md inventory.md] [--extra GLOB ...]
"""
from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

from common import dump, matches

DEFAULT_GLOBS = [
    "AGENTS.md", "**/AGENTS.md", "CLAUDE.md", "**/CLAUDE.md", "CLAUDE.local.md", "GEMINI.md",
    ".cursorrules", ".cursor/rules/**", ".windsurfrules", ".clinerules", ".clinerules/**",
    ".github/copilot-instructions.md", ".github/instructions/**",
    ".claude/**/*.md", "**/SKILL.md", "skills/**", ".agents/**",
    "docs/**/*.md", "ARCHITECTURE.md", "CONTRIBUTING.md", "**/adr/**/*.md", "**/specs/**/*.md",
    "**/*.mdc", "agents/*.md", ".claude/agents/**", ".claude/commands/**",
]
CODE_EXT = {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java", ".kt", ".rb", ".cs", ".php",
            ".swift", ".c", ".h", ".cpp", ".scala", ".sql", ".sh", ".toml", ".json", ".yaml", ".yml"}

MODAL = re.compile(r"\b(must|never|always|do not|don't|required?|only|forbidden|avoid|should not|shouldn't|prefer)\b", re.I)
MECHANICAL = re.compile(
    r"\b(import|naming|camel|snake|kebab|prefix|suffix|format|lint|eslint|ruff|prettier|type[sd]?|"
    r"test|coverage|directory|folder|file name|filename|max(imum)? \d+|line length|semicolon|indent|"
    r"license header|deprecated|console\.log|print\(|any\b|todo|env var|secret|commit message)\b", re.I)
BACKTICK = re.compile(r"`([^`]{2,80})`")
JUDGMENT = re.compile(r"\b(why|trade-?off|when in doubt|consider|judg|context|intent|because|prefer .* over|risk)\b", re.I)


def tracked_files(repo: Path) -> list[str]:
    try:
        out = subprocess.run(["git", "ls-files"], cwd=repo, capture_output=True, text=True, check=True).stdout
        return [l for l in out.splitlines() if l]
    except (subprocess.CalledProcessError, FileNotFoundError):
        return [str(p.relative_to(repo)) for p in repo.rglob("*") if p.is_file() and ".git" not in p.parts]


def split_claims(text: str) -> list[tuple[int, str]]:
    claims, in_code = [], False
    for n, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not s or s.startswith(("#", "---", "|--", "<!--")) or re.fullmatch(r"[\w-]+:.*", s) and n < 8:
            continue
        s = re.sub(r"^([-*+]|\d+[.)])\s+", "", s)
        for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z`])", s):
            if len(sent) > 12:
                claims.append((n, sent))
    return claims


def classify(claim: str, code_index: str) -> str:
    ticks = BACKTICK.findall(claim)
    in_code = [t for t in ticks if t.strip("()") and t.strip("()") in code_index]
    if MODAL.search(claim) and (MECHANICAL.search(claim) or ticks):
        return "enforceable"
    if in_code and not MODAL.search(claim):
        return "restates"
    if JUDGMENT.search(claim) or MODAL.search(claim):
        return "judgment"
    return "restates" if ticks else "judgment"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", type=Path)
    ap.add_argument("--out", type=Path, default=Path("inventory.json"))
    ap.add_argument("--md", type=Path)
    ap.add_argument("--extra", nargs="*", default=[])
    a = ap.parse_args(argv)

    files = tracked_files(a.repo)
    globs = DEFAULT_GLOBS + a.extra
    docs = sorted(f for f in files if matches(f, globs) and Path(f).suffix in {".md", ".mdc", ".txt", ""})
    code_index = "\n".join(
        (a.repo / f).read_text(errors="ignore") for f in files
        if Path(f).suffix in CODE_EXT and (a.repo / f).stat().st_size < 400_000)
    code_index += "\n" + "\n".join(files)

    rows, totals = [], {"restates": 0, "enforceable": 0, "judgment": 0}
    for f in docs:
        text = (a.repo / f).read_text(errors="ignore")
        claims = [{"line": n, "text": c, "hint": classify(c, code_index)} for n, c in split_claims(text)]
        for c in claims:
            totals[c["hint"]] += 1
        rows.append({"path": f, "bytes": len(text.encode()), "est_tokens": len(text.encode()) // 4, "claims": claims})

    report = {"files": rows, "total_bytes": sum(r["bytes"] for r in rows), "claim_hints": totals}
    dump(report, a.out)
    if a.md:
        lines = ["| file | bytes | ~tokens | restates | enforceable | judgment |", "|---|---:|---:|---:|---:|---:|"]
        for r in sorted(rows, key=lambda r: -r["bytes"]):
            k = {h: sum(c["hint"] == h for c in r["claims"]) for h in totals}
            lines.append(f"| {r['path']} | {r['bytes']} | {r['est_tokens']} | {k['restates']} | {k['enforceable']} | {k['judgment']} |")
        lines.append(f"\n**{len(rows)} files, {report['total_bytes']} bytes.** Claim hints: {totals}")
        a.md.write_text("\n".join(lines) + "\n")
    print(f"{len(rows)} files, {report['total_bytes']} bytes, hints={totals} -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
