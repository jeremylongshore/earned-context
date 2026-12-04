---
name: earned-context
description: Audit agent instructions, replace enforceable rules with checks, and test remaining context by blinded ablation. Use when pruning or measuring agent-facing text. Trigger with "audit my agent instructions" or "run earned-context".
allowed-tools: [Read, Edit, Write, Agent, "Bash(python *)", "Bash(git *)"]
version: 0.3.0
author: Jeremy Longshore (@jeremylongshore)
license: MIT
compatibility: Requires Claude Code with plugin agents, Python 3.10+, Git and Bash; live ablation needs authenticated agent/judge commands.
tags: [context-engineering, ablation, agent-instructions]
argument-hint: "[repo-path]"
---

# Earned context

## Overview

Replace enforceable rules with checks, delete code restatements, and retain judgment when ablation supports it. Spot-check `judgment` verdicts.

## Prerequisites

Use a committed repo and this plugin's agents. Before phase 3, read the [experiment guide](references/experiment.md) for authentication, isolation, margin and budget choices.

## Instructions

Use Read for evidence, Agent for subagents, Edit/Write for artifacts, and Bash for gates/Git. Script paths start here.

1. Run [inventory.py](scripts/inventory.py); give file batches to `claim-auditor`. Gate output with `validate_claims.py`. False claims are `restates` with current-code evidence.
2. Give each `enforceable` claim to an `enforcer` in its own worktree. Merge only after `prove_check.py` passes; unresolved claims become `judgment`. Delete restatements, condense judgment in the root file, install `agent_text_lint.py` in CI at current byte budgets, and commit **BASE**.
3. Follow the experiment guide: `task-miner` supplies calibrated tasks; customize the prereg and pilot the margin. Obtain user approval of the plan before `prereg.py lock`. Run `ablate.py` in CI, or use a local run with the same blinding. Keep the key, runs and grades unopened until the report exists.
4. Report the scorecard, then delete exactly the paths in `verdict.json`'s `delete` list; disclose `untested` paths. Run `failure-analyst`, send recurring check proposals to `enforcer`, and ship proven checks plus deletions in one PR with the scorecard. Recurring failures become checks, not prose.

## Output

Return `report/scorecard.md` and `report/verdict.json`: scores, winner, noise, coverage, text benefits/costs. Separate auto-loaded context from unopened files; neither proves disuse.

## Error Handling

On gate failure, diagnose the cause using the [recovery guide](references/experiment.md). Fix inputs in a new experiment; preserve locked plans and finished outputs. No failed or untested run justifies deletion.

## Examples

"Audit my agent instructions" starts at inventory; "measure whether domain docs help" starts ablation after pruning. See [runnable examples](references/experiment.md).

## Resources

Use the [prereg template](templates/prereg.example.json) for commands and budgets; the guide covers design and recovery. Script docstrings give CLI usage.
