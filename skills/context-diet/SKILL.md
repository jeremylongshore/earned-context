---
name: context-diet
description: Audit agent-facing text (AGENTS.md, CLAUDE.md, skills, cursor rules, architecture/spec docs), convert mechanically checkable rules into lints/tests/types, delete prose that restates code, then run a pre-registered, blinded A/B/C ablation to prove which remaining text earns its context window. Use when asked to prune, audit, slim down, or measure the value of agent instructions, rules, or skills.
---

# Context diet

Text an agent reads must beat code that enforces the same thing. Default verdict for any instruction is **delete**; it survives only by being an irreducible judgment call *and* winning the ablation.

All scripts are in `scripts/` (stdlib Python 3.10+). Run each with no args for usage. They enforce the protocol (locking, invariants, blinding, leak checks); this file only covers decisions the scripts can't make.

## 1. Inventory

`python scripts/inventory.py REPO --out inv.json --md inv.md`

Each claim gets a hint: `restates` / `enforceable` / `judgment`. Hints are heuristic — confirm every one by checking the code. Rules for the confirm pass:
- **restates**: true now in code, types, config, or file layout → delete. If it's *wrong* now, that's a bug in the doc; delete anyway.
- **enforceable**: could a script fail CI when violated? Then it is enforceable, even if writing the check takes an hour.
- **judgment**: needs intent, trade-offs, or knowledge not derivable from the repo (why a weird thing is the way it is, which of two valid approaches the team prefers, what not to touch and why).

## 2. Prune and enforce (in this order)

1. For every `enforceable` claim, add the check to the repo's existing tooling — lint rule, type, test, CI step, pre-commit — and confirm it fails on a violating example. Only then delete the prose.
2. Delete all `restates` claims.
3. Rewrite remaining judgment claims tersely in the root file. No headings-for-structure, no examples the code already shows.
4. Install the regrowth guard: copy `scripts/agent_text_lint.py` into the repo's CI with a `.context-diet.json` budget set to current size. It fails on budget overruns, dangling paths, and new enforceable-looking rules.
5. Commit. This commit is the **base** for step 3; condition A = everything left.

## 3. Blinded ablation

Set up in `ablation/` (copy from `templates/`):
- **Tasks (1–2)**: real tasks from repo history (revert a merged PR's change, reuse its issue text). Prompt must not mention docs/conventions.
- **Probes**: hidden stress tests stored *outside* the repo (`probe_dir`), printing `passed/total`. Include edge cases the original PR's tests didn't cover.
- **Rubric**: objective, point-allocated, checkable from a diff.
- **Conditions**: A = all text; B = root + domain docs only; C = minimal root only. Text bytes must strictly increase C→B→A.
- **Prune rule**: choose margin and statistic *now* (default: median, margin 2/10). Margin should exceed run-to-run noise you'd expect; don't tune it after seeing results.
- **Agent isolation**: point `agent.env.CLAUDE_CONFIG_DIR` (or equivalent) at an empty config so user-level memory, skills, and MCP servers are identical across runs.

Then, without editing the plan between steps:

```
python scripts/prereg.py lock ablation/prereg.json
python scripts/conditions.py ablation/prereg.json REPO BASE_SHA ablation/conds
python scripts/run.py ablation/prereg.json ablation/conds ablation/runs
python scripts/leak_audit.py ablation/prereg.json ablation/runs --out ablation/leaks.json
python scripts/blind.py ablation/prereg.json ablation/runs ablation/blinded ablation/key.json
python scripts/judge.py ablation/prereg.json ablation/blinded ablation/judge.json
python scripts/score.py ablation/prereg.json ablation/key.json ablation/judge.json ablation/leaks.json ablation/conds/manifest.json ablation/report
```

Judgment calls in this phase:
- **Leaks**: `score.py` refuses to score with leaks. Fix the cause and rerun the affected replicates (`run.py --only-missing` after deleting them); don't whitelist unless the "leak" is provably harmless, and write the reason in `allow_leaks`.
- **Judge**: a different model than the agent. Never give it the key, transcripts, or probe output.
- **Don't peek**: do not read `key.json` or per-run scores until `judge.json` is complete.

## 4. Report and delete

Report from `ablation/report/scorecard.md`: per-condition scores, the rule's decision, files never opened, where extra text hurt (larger set scored *lower*) vs helped.

- Delete every file in `verdict.json` → `delete`. No "keep it just in case".
- Never-opened skills in the winning condition: delete unless they're auto-loaded and were part of the winning delta.
- If per-task winners disagree, report it; still follow the overall rule.
- For each recurring failure across replicates (same probe failing, same rubric deduction), add a lint or test that catches it. Do not add prose.
- Ship the deletion + new checks as one PR with the scorecard in the description.
