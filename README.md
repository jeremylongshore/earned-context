# earned-context

> Every instruction you give an agent costs context. Measure which ones earn their place.

A Claude Code plugin with one skill, four subagents, and a deterministic orchestrator. It audits agent-facing text (AGENTS.md, CLAUDE.md, skills, cursor rules, design docs), turns enforceable rules into checks, and runs a pre-registered, blinded ablation to show which of the remaining text earns its place in the context window.

The original prompt came from **[Lauren (@poteto)](https://x.com/poteto)**. Jeremy Longshore turned it into a reusable skill and expanded it into this plugin, with executable gates, subagents, tests and evaluation tooling. Credit for the original prompt belongs to Lauren.

## Who does what

| Phase | Orchestrator | Subagent (model/effort) | Gate script |
|---|---|---|---|
| 1 Inventory | main session (skill) | `claim-auditor` (fable/medium) | `validate_claims.py` |
| 2 Enforce | main session (skill) | `enforcer` (fable/medium) | `prove_check.py` (passes on the clean tree, fails on the violation, can't edit the check) |
| 3 Ablate | **`ablate.py`, no LLM**, ideally in CI | `task-miner` (fable/medium) beforehand | `calibrate_probes.py`, hash lock, leak audit, judge-noise check |
| 4 Fix | main session (skill) | `failure-analyst` (fable/medium) → `enforcer` | `prove_check.py` |

The agent being tested and the judge are **not** subagents. Each runs as its own headless `claude -p` process, with settings/MCP isolation and transcript leak checks. An empty config directory requires separate authentication; the prereg template explains the OAuth and API-key options. These checks detect supported leak patterns; they are not an operating-system sandbox. The plan file refuses to lock if the judge and agent have the same configured model name.

## Model and effort

Every subagent is configured for **fable / medium**, marked `default-unmeasured` in `evals/agents/settings.json`. A Claude Code 2.1.335 smoke run confirmed the Fable model, but neither its JSON nor debug transcript exposed the inherited effort: **frontmatter effort remains unverified**. `tune_agents.py` passes `--effort` explicitly in the commands it controls and records that distinction. To replace a default with a measured winner:

```
python skills/earned-context/scripts/tune_agents.py . claim-auditor --grid haiku:medium,sonnet:medium,fable:medium
```

This runs the agent's seed cases (`evals/agents/<agent>/cases/`) through its gate script, chooses the first setting in the runner's cost-ranking order within the margin of the best pass rate, and rewrites both `settings.json` and the agent's frontmatter. It records time and reported cost, but selection uses that ranking rather than measured billing. `tests/test_agents.py` fails CI if the two disagree. Use `--dry-run` to record results without changing defaults.

## Scripts

| script | what it enforces |
|---|---|
| `inventory.py` | lists every agent-facing file with its byte size, and tags each claim restates / enforceable / judgment |
| `validate_claims.py` | auditor output: every claim gets a verdict, and every "restates" verdict cites a code line that actually says it; `--gold` scores agreement |
| `prove_check.py` | a check passes on the clean tree, fails on a violation, and the violation can't edit the check or CI config |
| `mine_tasks.py` | candidate tasks from git history; writes setup patches that never touch agent-facing text |
| `calibrate_probes.py` | probes pass on BASE (the solution) and fail on BASE + setup patch |
| `prereg.py` | hash-locks the plan; checks judge ≠ agent model, and that setup patches don't touch the text under test |
| `pilot.py` | runs one condition on a dedicated non-evaluation task before lock; reports shared run scores, spread and judge noise without pruning |
| `conditions.py` | builds A/B/C snapshots with no git history; fails if they differ outside the text under test, or if sizes don't strictly increase |
| `run.py` | fresh random workdirs, shuffled order, parallel runs, hidden probes |
| `leak_audit.py` | finds which files were actually opened; flags reads outside the workdir, probe access, git-history access, and context that differs between runs |
| `blind.py` | strips SHAs, branch names, labels, notes, and edits to the text under test; keeps the key separate |
| `judge.py` | has a separate model grade the blinded diff and build log; re-grades about 20% to measure its own noise |
| `score.py` | applies the pre-registered rule; refuses if judge noise ≥ margin; proposes deletions only for text a task actually exercised |
| `ablate.py` | runs the stages in order, with hashes of each finished stage's outputs, a budget cap, and resume |
| `cluster_failures.py` | groups recurring probe failures and rubric deductions for the failure-analyst |
| `tune_agents.py` | the model × effort grid per subagent, scored by its gate script |
| `agent_text_lint.py` | CI guard against regrowth: byte budgets, dangling paths, enforceable-looking rules |

## Install

```
/plugin install earned-context --marketplace jeremylongshore/earned-context
```

Or try it from a local clone without installing: `claude --plugin-dir /path/to/earned-context`.

Then ask: "run earned-context on this repo".

See [CHANGELOG.md](CHANGELOG.md) for release history.

## Run phase 3 in CI

Before locking, measure a dedicated non-evaluation task with
`python skills/earned-context/scripts/pilot.py PILOT_PREREG REPO BASE B --reps 3`.
It refuses locked plans and never changes the margin. The reported suggestion is
`max(run spread, weighted judge noise)`; choose the final margin at or above that
bound and **strictly greater than judge noise**, as the scoring gate requires.

`.github/workflows/ablate.yml` (manual trigger) needs an `ANTHROPIC_API_KEY` repository secret. It uploads only `report/`.

## Test

`pytest -q tests` runs 53 tests, including the full pipeline through `ablate.py` with a deterministic fake agent and judge, auth preflight, case setup/gates, the unlocked margin pilot, scorecard context categories, icon validation, tamper detection, the budget cap, the A0 pre-prune condition, skill reference links, and the published inventory example from an installed path containing spaces.

The skill scores **A (99/100)** under the Tons of Skills marketplace rubric
(validator v7.0 / schema 4.1.0), with no errors or warnings. All four agents pass
that validator; native `claude plugin validate .` also passes without warnings.
This is static validation, separate from the seed-case measurements below.
The skill is shorter after restructuring; the existing 4,500-byte skill budget
and 9,300-byte total budget remain unchanged. The linked experiment guide loads
on demand before ablation, rather than duplicating setup details in the entrypoint.

## Live results so far

The configured defaults (Fable, explicit medium effort in the tuning command) were run against seed cases through their real check scripts. Times and costs below are means per run:

| Agent | Runs | Score | Time / reported USD per run | Evidence |
|---|---|---|---|---|
| claim-auditor | 3 | 100% agreement with the gold labels | 13.0 s / $0.110 | [Prior record](evals/agents/claim-auditor/results.json) |
| enforcer | 2 | 2/2: check proven by `prove_check.py`, then the prose deleted | 20.8 s / $0.183 | [Prior record](evals/agents/enforcer/results.json) |
| task-miner | 2 | 2/2: probes pass on solved BASE and fail on setup-patched input | 66.9 s / $0.527 | [New seed run](evals/agents/task-miner/results.json) |
| failure-analyst | 2 | 2/2: only the recurring failure receives a mechanical-check proposal, with exact failing runs | 19.7 s / $0.095 | [New seed run](evals/agents/failure-analyst/results.json) |

The first two rows preserve earlier measurements; they were not rerun for this update. Costs are Claude CLI-reported estimates, not invoices. Each agent has only one synthetic seed case: these passes do not establish broad reliability or the cheapest model/effort setting. All four settings remain unchanged. Grow `evals/agents/*/cases/` before using a competitive tuning grid to select defaults.

## Credits

**Original prompt: [Lauren (@poteto)](https://x.com/poteto).** Her prompt supplied the core method: replace mechanically enforceable agent instructions with executable checks, then evaluate the remaining context with a pre-registered, blinded A/B/C ablation.

**Implementation and extensions: [Jeremy Longshore](https://github.com/jeremylongshore).** This repository turns that prompt into a reusable Claude Code skill and expands it with four subagents, deterministic Python orchestration, calibrated probe gates, authentication preflight, a margin pilot, context-leak checks, scorecards and regression tests.

Thank you, Lauren, for sharing the prompt that started this project. This is an independent implementation, not an official SpaceX or Grok project.

## License

MIT. See [LICENSE](LICENSE).
