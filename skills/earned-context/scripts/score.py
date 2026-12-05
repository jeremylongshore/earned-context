#!/usr/bin/env python3
"""Unblind, combine judge + probe scores, apply the PRE-REGISTERED prune rule,
and write the scorecard.

usage: score.py PREREG KEY_JSON JUDGE_JSON LEAK_AUDIT_JSON CONDITIONS_MANIFEST OUT_DIR

run score = scale * (judge_weight * judge/scale + probe_weight * probe_frac)
Writes OUT_DIR/scorecard.md and OUT_DIR/verdict.json. Exit 1 if the plan
changed since lock, a run is ungraded, or leaks were found (unless
prereg.allow_leaks lists the run ids explicitly, with a reason).
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

from common import PreregError, apply_prune_rule, coverage, dump, load_prereg, matches, stat


def run_score(sc: dict, judge_score: float, probe_fraction: float) -> float:
    scale = sc.get("scale", 10)
    return scale * (sc.get("judge_weight", 0.5) * judge_score / scale
                    + sc.get("probe_weight", 0.5) * probe_fraction)


def weighted_judge_noise(sc: dict, grades: dict, repeat: dict) -> float:
    return max((abs(row["score"] - grades[bid]["score"]) * sc.get("judge_weight", 0.5)
                for bid, row in repeat.items() if bid in grades), default=0.0)


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 6:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        pr = load_prereg(Path(argv[0]))
    except PreregError as e:
        print(f"PREREG ERROR: {e}", file=sys.stderr)
        return 1
    key, judge, leaks, manifest = (json.loads(Path(p).read_text()) for p in argv[1:5])
    out = Path(argv[5])
    sc = pr["scoring"]
    scale = sc.get("scale", 10)

    missing = [b for b in key if b not in judge]
    if missing:
        print(f"ungraded runs: {missing}", file=sys.stderr)
        return 1
    allowed = set(pr.get("allow_leaks", {}))
    leaky = {r["run"] for r in leaks["runs"] if r["leaks"]} - allowed
    if leaky or leaks.get("context_differs_between_runs"):
        print(f"leaks block scoring: runs={sorted(leaky)} context_differs={leaks.get('context_differs_between_runs')}",
              file=sys.stderr)
        return 1

    per = defaultdict(lambda: defaultdict(list))  # task -> cond -> [score]
    rows = []
    for bid, k in key.items():
        total = run_score(sc, judge[bid]["score"], k["probe"]["frac"])
        per[k["task"]][k["condition"]].append(total)
        per["__all__"][k["condition"]].append(total)
        rows.append((k["task"], k["condition"], k["replicate"], judge[bid]["score"], k["probe"]["frac"], total))

    order, rule = pr["order"], pr["prune_rule"]

    # Judge noise: if re-grading the same blinded diff moves the total by ~margin, the rule is reading noise.
    rep_path = Path(argv[2]).with_name(Path(argv[2]).stem + ".repeat.json")
    judge_noise = None
    if pr["scoring"].get("judge_repeat_frac", 0.2) > 0:
        if not rep_path.exists():
            print(f"missing judge repeat file {rep_path}; run judge.py to completion", file=sys.stderr)
            return 1
        rep = json.loads(rep_path.read_text())
        judge_noise = weighted_judge_noise(sc, judge, rep)
        if judge_noise >= rule["margin"]:
            print(f"judge noise {judge_noise:.2f} >= margin {rule['margin']}: raise probe_weight, tighten "
                  "the rubric, or pre-register a larger margin in a new experiment", file=sys.stderr)
            return 1
    verdicts = {t: apply_prune_rule(per[t], order, rule) for t in per}
    overall = verdicts["__all__"]

    # Which text files were never opened in any run of a condition that contained them.
    opened = defaultdict(set)
    for r in leaks["runs"]:
        opened[r["condition"]].update(r["opened"])
    unopened = {c: set(manifest["conditions"][c]["text_files"]) - opened[c] for c in order}
    annotated_auto = set(leaks.get("auto_loaded_note", []))
    auto_loaded = {c: sorted(p for p in unopened[c] if matches(p, annotated_auto)) for c in order}
    never = {c: sorted(unopened[c] - set(auto_loaded[c])) for c in order}
    skills_never = {c: [f for f in never[c] if f.endswith("SKILL.md")] for c in order}

    md = [f"# Context ablation scorecard\n",
          f"Prune rule (pre-registered): keep a larger text set only if its **{rule['statistic']}** beats the "
          f"smaller set by **>= {rule['margin']}** points (of {scale}).\n",
          "| condition | text bytes | " + " | ".join(f"{t} {rule['statistic']}" for t in per if t != "__all__")
          + f" | overall {rule['statistic']} | min | max |", "|---|---:|" + "---:|" * (len(per) + 1)]
    for c in order:
        cells = [f"{stat(per[t][c], rule['statistic']):.2f}" for t in per if t != "__all__"]
        allv = per["__all__"][c]
        md.append(f"| {c} | {manifest['conditions'][c]['text_bytes']} | " + " | ".join(cells)
                  + f" | **{stat(allv, rule['statistic']):.2f}** | {min(allv):.2f} | {max(allv):.2f} |")
    md.append("\n## Decision\n")
    for s in overall["steps"]:
        md.append(f"- {s['larger']} vs {s['vs']}: delta {s['delta']:+.2f} -> "
                  + ("earns its context" if s["earns_context"] else "does NOT earn its context"))
    md.append(f"\n**Winner: {overall['winner']}.** Conditions that did not earn their context: {overall['drop'] or 'none'}.\n")
    md.append(f"Judge noise (max re-grade delta, weighted): {judge_noise if judge_noise is not None else 'not measured'}\n")
    disagree = {t: v["winner"] for t, v in verdicts.items() if t != "__all__" and v["winner"] != overall["winner"]}
    if disagree:
        md.append(f"Per-task winners disagree with overall: {disagree} — inspect before deleting.\n")
    md.append("## Auto-loaded, never explicitly opened\n")
    md.append("From leak audit's auto_loaded_note: these files can affect context without an explicit read; "
              "do not interpret them as unused. The annotation is not runtime proof of prompt loading.\n")
    for c in order:
        md.append(f"- {c}: {auto_loaded[c] or 'none'}")
    md.append("\n## Never opened (excluding annotated auto-loaded files; zero explicit reads across replicates)\n")
    for c in order:
        md.append(f"- {c}: {never[c] or 'none'}")
    md.append("\n## Runs\n\n| task | cond | rep | judge | probe | total |\n|---|---|---:|---:|---:|---:|")
    for t, c, r, j, p, tot in sorted(rows):
        md.append(f"| {t} | {c} | {r} | {j:.1f} | {p:.2f} | {tot:.2f} |")
    out.mkdir(parents=True, exist_ok=True)
    keep_files = manifest["conditions"][overall["winner"]]["text_files"]
    base_conds = [c for c in order if not pr["conditions"][c].get("base")]
    in_base = set(manifest["conditions"][base_conds[-1]]["text_files"]) if base_conds else set()
    losers = sorted(in_base - set(keep_files))
    covered, untested = coverage(losers, pr["tasks"])
    delete_files = covered
    pinned_winner = bool(pr["conditions"][overall["winner"]].get("base"))
    restore = sorted(set(keep_files) - in_base) if pinned_winner else []
    if pinned_winner:
        delete_files = []  # pruning already hurt; deleting more on top of it is not supported by this result
    if pinned_winner:
        md.append(f"\n**{overall['winner']} pins base {pr['conditions'][overall['winner']]['base']} and won: "
                  "the prune step cost quality. Revert it for the files below before deleting anything.**\n")
        md += [f"- restore {f}" for f in restore] or ["- (text identical; the difference is in code)"]
    md.append("\n## Delete (tested by a task and did not earn its context)\n")
    md += [f"- {f}" for f in delete_files] or ["- none"]
    md.append("\n## Untested (no task exercises it: NOT deleted; add a task or decide by hand)\n")
    md += [f"- {f}" for f in untested] or ["- none"]
    (out / "scorecard.md").write_text("\n".join(md) + "\n")
    dump({"winner": overall["winner"], "per_task": verdicts, "keep": keep_files, "delete": delete_files,
          "untested": untested, "judge_noise": judge_noise, "restore": restore,
          "never_opened": never, "skills_never_opened": skills_never,
          "auto_loaded_never_opened": auto_loaded}, out / "verdict.json")
    print((out / "scorecard.md").read_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
