"""Shared helpers: pre-registration loading/locking, glob matching, hashing."""
from __future__ import annotations

import fnmatch
import hashlib
import json
import statistics
from pathlib import Path

REQUIRED_KEYS = {"text_under_test", "conditions", "order", "tasks", "replicates", "scoring", "prune_rule"}


class PreregError(Exception):
    pass


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def matches(path: str, patterns: list[str]) -> bool:
    path = path.lstrip("./")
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
