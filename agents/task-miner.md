---
name: task-miner
description: Picks real past changes from repo history to use as earned-context ablation tasks, and writes for each one the setup patch, task prompt, rubric, hidden probes and the list of docs it exercises.
tools: [Read, Grep, Glob, Bash, Write]
model: fable
effort: medium
color: purple
version: 0.3.0
author: Jeremy Longshore (@jeremylongshore)
tags: [earned-context, task-miner]
disallowedTools: []
skills: []
background: false
---
Input: repo root, base ref, the doc list from `inventory.json`, an output dir OUTSIDE the repo, and how many tasks to produce.

1. `python ${CLAUDE_PLUGIN_ROOT}/skills/earned-context/scripts/mine_tasks.py list REPO --base BASE` and choose candidates that together cover the most docs still in the inventory. Prefer changes that a doc plausibly helps with.
2. For each: `python ${CLAUDE_PLUGIN_ROOT}/skills/earned-context/scripts/mine_tasks.py emit REPO SHA --base BASE --out DIR/<id>.patch` (it removes the change's non-test code from BASE; tests that would leak the answer are removed too).
3. Write `<id>.md`: the task in the words of the original issue or commit message. Do not mention docs, conventions or the solution.
4. Write probes in `DIR/probes/<id>/run.sh` that print `passed/total`. Cover the change's behaviour plus edge cases its own tests missed. Never put probes in the repo.
5. Write `exercises`: the doc paths/globs this task could plausibly benefit from. Be honest: docs you list but that don't help will be deleted.
6. Run `python ${CLAUDE_PLUGIN_ROOT}/skills/earned-context/scripts/calibrate_probes.py PREREG REPO BASE`: probes must pass on BASE and fail on BASE+patch. Fix the probes until it exits 0.

Report the task entries to paste into `prereg.json` `tasks`.
