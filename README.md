# context-diet

A Claude Code plugin with one skill, four subagents, and a deterministic orchestrator. It audits agent-facing text (AGENTS.md, CLAUDE.md, skills, cursor rules, design docs), turns enforceable rules into checks, and runs a pre-registered, blinded ablation to show which of the remaining text earns its place in the context window.

## Who does what

| Phase | Orchestrator | Subagent (model/effort) | Gate script |
|---|---|---|---|
| 1 Inventory | main session (skill) | `claim-auditor` (fable/medium) | `validate_claims.py` |
| 2 Enforce | main session (skill) | `enforcer` (fable/medium) | `prove_check.py` (passes on the clean tree, fails on the violation, can't edit the check) |
| 3 Ablate | **`ablate.py`, no LLM**, ideally in CI | `task-miner` (fable/medium) beforehand | `calibrate_probes.py`, hash lock, leak audit, judge-noise check |
| 4 Fix | main session (skill) | `failure-analyst` (fable/medium) → `enforcer` | `prove_check.py` |

The agent being tested and the judge are **not** subagents. Each runs as its own headless `claude -p` process with isolated config, so nothing from the orchestrating session leaks in. The plan file refuses to lock if the judge's model is the same as the agent's.

## Model and effort

Every subagent currently runs on **fable / medium**, marked `default-unmeasured` in `evals/agents/settings.json`. To replace a default with a measured winner:

```
python skills/context-diet/scripts/tune_agents.py . claim-auditor --grid haiku:medium,sonnet:medium,fable:medium
```

This runs the agent's seed cases (`evals/agents/<agent>/cases/`) through its gate script, picks the cheapest setting within the margin of the best, and rewrites both `settings.json` and the agent's frontmatter. `tests/test_agents.py` fails CI if the two disagree.

## Scripts

| script | what it enforces |
|---|---|
| `inventory.py` | lists every agent-facing file with its byte size, and tags each claim restates / enforceable / judgment |
| `validate_claims.py` | auditor output: every claim gets a verdict, and every "restates" verdict cites a code line that actually says it; `--gold` scores agreement |
| `prove_check.py` | a check passes on the clean tree, fails on a violation, and the violation can't edit the check or CI config |
| `mine_tasks.py` | candidate tasks from git history; writes setup patches that never touch agent-facing text |
| `calibrate_probes.py` | probes pass on BASE (the solution) and fail on BASE + setup patch |
| `prereg.py` | hash-locks the plan; checks judge ≠ agent model, and that setup patches don't touch the text under test |
| `conditions.py` | builds A/B/C snapshots with no git history; fails if they differ outside the text under test, or if sizes don't strictly increase |
| `run.py` | fresh random workdirs, shuffled order, parallel runs, hidden probes |
| `leak_audit.py` | finds which files were actually opened; flags reads outside the workdir, probe access, git-history access, and context that differs between runs |
| `blind.py` | strips SHAs, branch names, labels, notes, and edits to the text under test; keeps the key separate |
| `judge.py` | has a separate model grade the blinded diff and build log; re-grades about 20% to measure its own noise |
| `score.py` | applies the pre-registered rule; refuses if judge noise ≥ margin; deletes only text a task actually exercised |
| `ablate.py` | runs the stages in order, with hashes of each finished stage's outputs, a budget cap, and resume |
| `cluster_failures.py` | groups recurring probe failures and rubric deductions for the failure-analyst |
| `tune_agents.py` | the model × effort grid per subagent, scored by its gate script |
| `agent_text_lint.py` | CI guard against regrowth: byte budgets, dangling paths, enforceable-looking rules |

## Install

```
claude --plugin-dir /path/to/context-diet     # try it
# or add this repo to a plugin marketplace and install it there
```

Then ask: "run context-diet on this repo".

## Run phase 3 in CI

`.github/workflows/ablate.yml` (manual trigger) needs an `ANTHROPIC_API_KEY` repository secret. It uploads only `report/`.

## Test

`pytest -q tests` runs 35 tests, including the full pipeline through `ablate.py` with a deterministic fake agent and judge, tamper detection, and the budget cap.
