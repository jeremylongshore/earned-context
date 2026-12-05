# Cursor host guide

## Install and dispatch

Use the main branch containing `.cursor-plugin/plugin.json`; the v0.4.0 tag
predates Cursor packaging. For a local clone, launch Cursor's CLI with
`cursor-agent --plugin-dir /absolute/path/to/earned-context`. In the editor,
use the plugin from an imported marketplace or its reviewed marketplace listing
once available. A repository manifest is not marketplace approval.

The Cursor manifest discovers the shared `skills/` directory and the generated
`.cursor-plugin/agents/` definitions. It explicitly replaces default agent
discovery, so the Claude definitions in `agents/` are not loaded a second time.
`build_cursor.py` derives those definitions from the canonical agents and
`evals/agents/settings.json`. Rebuild after changing a canonical definition;
`--check` verifies them without writing. Unknown model aliases and inconsistent
settings fail instead of silently selecting a different model.

Cursor definitions map Fable/medium to `claude-fable-5-2[effort=medium]` and use
`${CURSOR_PLUGIN_ROOT}` with quoted script paths. These are requested settings;
account/model access restrictions can change what the host actually runs.
Existing live Fable results were measured with Claude Code and do not establish
Cursor reliability or verify inherited effort on Cursor.

## Run a Cursor ablation

Start from [the Cursor prereg template](../templates/prereg.cursor.example.json).
It runs both worker and judge through `cursor-agent`; the default prereg template
continues using Claude Code. No provider calls occur when rendering packaging,
inventorying files, validating metadata or running the fixture tests.

Before approval and lock:

1. Replace task, rubric and probe paths, and calibrate probes against BASE.
2. Create separate private, empty Cursor config directories and an empty judge
   workspace outside the repository. Replace their absolute placeholders in
   `agent.env`, `judge.env` and `judge.cmd`. Do not point the judge at the target
   repo or ablation artifacts.
3. Supply `CURSOR_API_KEY` in the process environment, never in the prereg or
   committed files. Fresh `CURSOR_CONFIG_DIR` directories do not inherit OAuth
   authentication. Both worker and judge must authenticate separately.
4. Select the actual worker and a different judge model in their `model` fields.
   Cursor receives the prompt as a quoted `{prompt}` argument; judge `{model}`
   also comes from the locked plan. Measure a non-eval pilot and choose the
   margin before locking, using the shared experiment guide.
5. Review the worker's `--force` permission grant. Use disposable workdirs with
   no credentials or private data; review setup/build/probe shell commands.
   The judge runs in read-only `ask` mode. These controls are not an OS sandbox.

`agent_preflight` makes one tiny call with the exact worker command/environment
before scheduling experiment runs. It does not authenticate or preflight the
judge. Failed judge commands are rejected even if stdout contains a score.

The leak audit recognizes Cursor's `tool_call` started events, including
protobuf-oneof and direct-key representations, for reads, grep, glob, directory
listing, semantic search and shell commands. Completion events are not counted
twice. `agent.host: cursor` selects annotations for `AGENTS.md`, `.cursorrules`
and `.cursor/rules/**`; these identify potentially automatic context, not proof
that a conditional rule was loaded. Inspect actual conditions and host behavior
before interpreting unopened files. The audit is a supported-pattern detector,
not exhaustive observation of every possible tool or a filesystem boundary.

## Sources

- [Cursor plugin reference](https://cursor.com/docs/plugins/building)
- [Cursor subagent reference](https://cursor.com/docs/subagents)
- [Cursor's submission review skill](https://github.com/cursor/plugins/blob/a19705b938adff9da71d626b13e8c7901370f8ef/create-plugin/skills/review-plugin-submission/SKILL.md)
- [Pinned plugin manifest schema](https://github.com/cursor/plugins/blob/a19705b938adff9da71d626b13e8c7901370f8ef/schemas/plugin.schema.json)
