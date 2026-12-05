# Experiment design and recovery

Read this before planning phase 3. Commands below resolve either host's plugin
root and use `EC_REPO` for the committed target repository. Set
`EC_OUT` to a writable scratch directory outside the target. Paths may contain
spaces. The scripts use Python's standard library; pytest is needed for tests.

## Example: inventory without a model call

This reads tracked agent-facing files and writes hints for the claim-auditor;
it does not make deletion decisions or edit the target. Its labels are hints,
not validated judgments.

```bash
set -eu
EC_PLUGIN_ROOT="${CURSOR_PLUGIN_ROOT:-${CLAUDE_PLUGIN_ROOT:-}}"
: "${EC_PLUGIN_ROOT:?set the installed plugin directory}"
: "${EC_REPO:?set the target repository}"
: "${EC_OUT:?set an output directory outside the target}"
python "$EC_PLUGIN_ROOT/skills/earned-context/scripts/inventory.py" \
  "$EC_REPO" --out "$EC_OUT/inventory.json" --md "$EC_OUT/inventory.md"
```

Send the resulting inventory, file batches and target root to claim-auditor.
For each claim it returns `path`, `line`, and a verdict: `restates` needs
`evidence` (`file:line`), `enforceable` needs `check_idea`, and `judgment` needs
`why`. Accept that JSON only after `validate_claims.py` exits zero. The gate
checks coverage and evidence shape; human spot-checking is still needed.

## Choose tasks and conditions

After phase 2 is committed as BASE, task-miner selects 1–2 historical changes
and writes setup patches, task prompts, a rubric, hidden probes and `exercises`.
Run `calibrate_probes.py --allow-unlocked` on the draft prereg: probes must pass
on the solved BASE and fail after the setup patch. Keep probes outside the
target; listing a document in `exercises` is an honest coverage claim, not
evidence that its content helped.

Start with the linked prereg template in SKILL.md. Configure A as the full
post-prune text, B as root plus selected domain docs, and C as minimal root.
The kept text sets must be strict subsets, C < B < A, with no code differences.
An optional A0 can pin the pre-prune base. Use the team's actual agent model and
a different configured judge model. Configure task commands, timeouts,
replicates, parallelism and `budget.max_agent_runs` before approval.

The budget caps agent runs, not dollars or judge calls. CLI-reported costs are
estimates. Start with synthetic fixtures before paying for a live experiment.

## Example: pilot before approval and lock

Use a separate, **unlocked** pilot prereg with exactly one dedicated non-eval
task, at least three replicates and judge repeats enabled. Once its paths and
commands are configured, this call runs the agent and judge and may incur cost:

```bash
python "$EC_PLUGIN_ROOT/skills/earned-context/scripts/pilot.py" \
  "$EC_PILOT_PREREG" "$EC_REPO" "$EC_BASE" B --reps 3 --out "$EC_OUT/pilot.json"
```

The observed margin lower bound is `max(run spread, weighted judge noise)`.
Choose the final margin at or above that bound **and strictly greater than
judge noise**, with explicit headroom if both are zero. Put it into the final
prereg before approval; the pilot neither modifies nor locks the plan. Pilot
tasks are excluded from the final evaluation.

Show the user the final tasks, condition sets, models, scoring, margin and
budget. After approval, lock with `prereg.py lock PREREG`, then execute
`ablate.py PREREG REPO BASE WORKDIR`. Prefer the repository's manual `ablate`
workflow so the interactive session receives only the report. A local run
requires the same key/transcript blinding boundary.

## Authentication and isolation

For Cursor-hosted workflows and Cursor CLI experiment workers/judges, read the
[Cursor host guide](cursor.md) and use its separate prereg template. The default
template below retains Claude Code commands.

The prereg template's `_auth` field explains authentication. With OAuth, retain
the authenticated Claude config and use `--setting-sources project
--strict-mcp-config` to isolate settings and MCP. An empty `CLAUDE_CONFIG_DIR`
needs separately supplied authentication, such as an API key supplied through
the process environment. Never put credentials in prereg JSON or output.

The exact agent command/environment receives one tiny authentication preflight
before scheduling runs. That extra call is outside `max_agent_runs`. Agent and
judge commands must both authenticate; an agent preflight is not judge proof.
Settings isolation and transcript checks are not an operating-system sandbox.
Review target build/probe commands and use disposable workdirs without secrets.

## Recovery and interpretation

| Failure | Recovery |
|---|---|
| Authentication preflight fails | Fix the configured command/environment using the template; don't schedule paid runs until it succeeds. |
| Claim or enforcer gate fails | Repair the proposed artifact; an unenforceable claim remains judgment. Never delete on an unproven check. |
| Probe passes on broken input | Repair task/probes and recalibrate before approval and lock. |
| Lock, output hash, context leak or judge-noise gate fails | Preserve evidence; diagnose, correct inputs and create a new experiment. Do not edit locked plans or completed outputs. |
| Run interrupted without changed inputs or outputs | Reinvoke the same `ablate.py` command to resume verified completed stages and missing runs. |
| Scorecard lists unopened text | Inspect coverage and `auto_loaded_note`; absence of an explicit read is not proof the text was unused. |

The scorecard separates auto-loaded-but-never-explicitly-opened files from other
unopened files. These are audit annotations, not runtime proof of loading.
Only `verdict.json`'s `delete` list authorizes evidence-based pruning within the
approved task; `untested` files stay. Review per-task disagreements with the
overall winner. failure-analyst proposes checks for recurring failures, then
enforcer must prove them before checks and deletions ship together.
