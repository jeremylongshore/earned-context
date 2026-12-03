# context-diet

A Claude Code / Agent Skills skill that audits agent-facing text (AGENTS.md, CLAUDE.md, skills, cursor rules, design docs), turns enforceable rules into lints and tests, and runs a pre-registered, blinded ablation to show which of the remaining text earns its place in the context window.

The protocol lives in code, not prose:

| script | what it enforces |
|---|---|
| `inventory.py` | lists every agent-facing file with its byte size, and tags each claim restates / enforceable / judgment |
| `prereg.py` | hash-locks the plan; every later step refuses to run if the plan changes |
| `conditions.py` | builds A/B/C snapshots from one base with no git history; fails if they differ outside the text under test, or if the byte sizes don't strictly increase |
| `run.py` | runs N replicates per condition in fresh random workdirs, in shuffled order, with hidden probes |
| `leak_audit.py` | finds which files were actually opened; flags reads outside the workdir, probe access, git-history access, and context that differs between runs |
| `blind.py` | strips SHAs, branch names, labels, notes, and edits to the text under test; keeps the key separate |
| `judge.py` | has a separate model grade the blinded diff and build log against the rubric |
| `score.py` | unblinds the scores, applies the pre-registered prune rule, and writes the scorecard and the delete list |
| `agent_text_lint.py` | CI guard against regrowth: byte budgets, dangling paths, enforceable-looking rules |

## Install

```
cp -r skills/context-diet ~/.claude/skills/        # personal
cp -r skills/context-diet <repo>/.claude/skills/   # per project
```

Then ask: "run context-diet on this repo".

## Test

`pytest -q tests`. The end-to-end test runs the full pipeline with a deterministic fake agent and judge, and asserts the prune decision.
