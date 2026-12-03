"""Shared helpers: pre-registration loading/locking, glob matching, hashing."""
from __future__ import annotations

import fnmatch
import hashlib
import json
import re
import statistics
from pathlib import Path

REQUIRED_KEYS = {"text_under_test", "conditions", "order", "tasks", "replicates", "scoring", "prune_rule"}


class PreregError(Exception):
    pass


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def matches(path: str, patterns: list[str]) -> bool:
    while path.startswith("./"):
        path = path[2:]
    path = path.lstrip("/")
    for pat in patterns:
        # `**/` also matches zero directories (docs/**/*.md matches docs/a.md; **/X matches X)
        if fnmatch.fnmatchcase(path, pat) or ("**/" in pat and fnmatch.fnmatchcase(path, pat.replace("**/", ""))):
            return True
        if pat.endswith("/**") and (path == pat[:-3] or path.startswith(pat[:-2])):
            return True
    return False


def load_prereg(path: Path, require_lock: bool = True) -> dict:
    path = Path(path)
    data = json.loads(path.read_text())
    missing = REQUIRED_KEYS - data.keys()
    if missing:
        raise PreregError(f"prereg missing keys: {sorted(missing)}")
    if set(data["order"]) != set(data["conditions"]):
        raise PreregError("'order' must list every condition exactly once (smallest text set first)")
    if data["replicates"] < 3:
        raise PreregError("replicates must be >= 3")
    rule = data["prune_rule"]
    if rule.get("statistic") not in {"median", "mean", "min"} or "margin" not in rule:
        raise PreregError("prune_rule needs statistic in {median,mean,min} and margin")
    am, jm = data.get("agent", {}).get("model"), data.get("judge", {}).get("model")
    if data.get("judge") and not jm:
        raise PreregError("judge.model must be set (and differ from agent.model)")
    if am and jm and am == jm:
        raise PreregError(f"judge.model must differ from agent.model (both {am})")
    for t in data["tasks"]:
        sp = t.get("setup_patch")
        if sp and Path(sp).exists():
            touched = [p for p in re.findall(r"^\+\+\+ b/(\S+)|^--- a/(\S+)", Path(sp).read_text(errors="ignore"), re.M)
                       for p in p if p]
            bad = [p for p in touched if matches(p, data["text_under_test"])]
            if bad:
                raise PreregError(f"task {t['id']} setup_patch touches text under test: {bad}")
    if require_lock:
        lock = path.with_suffix(path.suffix + ".lock")
        if not lock.exists():
            raise PreregError(f"{path} is not locked; run `prereg.py lock {path}` before any run")
        if lock.read_text().strip() != sha256_file(path):
            raise PreregError(f"{path} changed after it was locked — pre-registration violated")
    return data


def stat(values: list[float], name: str) -> float:
    if not values:
        return float("nan")
    return {"median": statistics.median, "mean": statistics.fmean, "min": min}[name](values)


def apply_prune_rule(scores: dict[str, list[float]], order: list[str], rule: dict) -> dict:
    """Walk from the smallest text set upward. A larger set only displaces the
    current winner if it beats it by at least `margin` on the chosen statistic."""
    s = {c: stat(scores.get(c, []), rule["statistic"]) for c in order}
    winner = order[0]
    steps = []
    for cand in order[1:]:
        delta = s[cand] - s[winner]
        earns = delta >= rule["margin"]
        steps.append({"larger": cand, "vs": winner, "delta": round(delta, 3), "earns_context": earns})
        if earns:
            winner = cand
    return {"stats": s, "winner": winner, "steps": steps,
            "drop": [c for c in order if order.index(c) > order.index(winner)]}


def dump(obj, path: Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")


def coverage(text_files: list[str], tasks: list[dict]) -> tuple[list[str], list[str]]:
    """Split text files into (covered, untested) by each task's `exercises` globs.
    Untested text was never given a chance to help, so the prune rule can't delete it."""
    globs = [g for t in tasks for g in t.get("exercises", [])]
    covered = [f for f in text_files if matches(f, globs)]
    return covered, [f for f in text_files if f not in covered]
