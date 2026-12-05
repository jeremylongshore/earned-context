# earned-context: Cursor submission details

Publisher-facing information for the submission form. This file is not a
marketplace acceptance receipt. Submit the repository's main branch containing
Cursor packaging; the v0.4.0 tag contains the preceding Claude-only release.

| Field | Value |
|---|---|
| Plugin | earned-context |
| Display name | Earned Context |
| Repository | https://github.com/jeremylongshore/earned-context |
| Publisher / implementation | Jeremy Longshore |
| Original prompt | Lauren (@poteto), https://x.com/poteto |
| Category | Developer Tools |
| License | MIT |
| Manifest | `.cursor-plugin/plugin.json` |
| Logo | `.claude-plugin/icon.png` |
| Documentation | https://github.com/jeremylongshore/earned-context#readme |
| Support | https://github.com/jeremylongshore/earned-context/issues |
| Submission portal | https://cursor.com/marketplace/publish |

## Description

Measure which agent instructions earn their context. Earned Context audits
agent-facing files, converts enforceable prose into proven mechanical checks,
and evaluates remaining instructions with preregistered, blinded ablation.

One skill and four specialized agents cover claim auditing, enforcement,
historical task mining and recurring-failure analysis. Standard-library Python
tools calibrate probes, lock plans, run isolated snapshots, audit supported
transcript leaks and produce evidence-backed scorecards. A pre-lock pilot
reports scoring spread and judge noise. Deletion proposals are limited to
documents covered by the tasks; unopened and auto-loaded context are reported
separately.

The original prompt is Lauren's (@poteto). Jeremy Longshore implemented and
extended it into this independent plugin. It is not an official Cursor, SpaceX
or Grok project and does not imply endorsement.

## Dependencies and data handling

Local inventory and gates need Python 3.10+, Git and Bash. The fixture suite
uses pytest and jsonschema from `requirements-test.txt`. Live experiments need an authenticated
Cursor CLI (or Claude Code when using the default template) and accessible
models. Users choose and approve their preregistered plan before locking.

The plugin has no hosted backend, telemetry service or bundled MCP server.
Live worker and judge commands send task/code content to the user's configured
model provider and can incur provider charges. Keep credentials in the process
environment, not the plan or committed files. Review shell commands and use
disposable workdirs without sensitive data; config isolation and transcript
checks are not a security sandbox.

## Validation scope supplied for review

- 66 offline pytest cases, including full Claude-format and Cursor-format
  fixture ablations, argument quoting, drift detection and installed paths.
- Grade A (99/100) under the Tons of Skills static marketplace rubric; this is
  a local rubric result, not Cursor approval or certification.
- Native Claude plugin validation and Cursor's pinned upstream manifest schemas.
- Existing live seed measurements were performed through Claude Code, with
  their limited synthetic scope documented in the README.

The local Cursor CLI is signed out, so live Cursor inference and inherited
model/effort telemetry are unverified. [GitHub CI on the Cursor implementation
commit](https://github.com/jeremylongshore/earned-context/actions/runs/47550829976)
passed all 66 tests, the agent-text budget check and Cursor packaging drift
check. The publisher portal requires an authenticated account before the
submission form is available.
