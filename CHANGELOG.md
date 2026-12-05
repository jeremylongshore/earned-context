# Changelog

All notable changes to earned-context are documented here. The format follows
Keep a Changelog, and releases use Semantic Versioning.

## [Unreleased]

### Added

- Cursor plugin and marketplace manifests, with four generated agent definitions
  derived from the canonical Claude agents and measured-setting registry.
- Cursor CLI worker/judge prereg template, host setup guide, packaging drift
  checks and fixtures for Cursor stream-json transcripts.

### Fixed

- Audit Cursor tool-call reads, searches and shell commands instead of silently
  ignoring them; annotate potentially auto-loaded Cursor rules in scorecards.
- Pass judge prompt/model arguments with shell quoting and support isolated
  judge environments; reject nonzero judge commands even if they print a score.
- Resolve inventory script paths from either host's plugin-root environment.

## [0.4.0] - 2026-12-03

First tagged release, including all 15 source commits through `eb2f09b`.

### Added

- One agent-instruction audit skill and four subagents: claim-auditor, enforcer,
  task-miner and failure-analyst, with deterministic output gates.
- Standard-library Python orchestration for preregistered, blinded A/B/C
  ablation, optional pre-prune A0, calibrated hidden probes, stage hashes,
  run budgets, transcript leak checks, judge repeats and scorecards.
- A pre-lock margin pilot that reports run-to-run spread and weighted judge
  noise without modifying the plan or making deletion decisions.
- Per-case agent-evaluation setup commands, git-history and recurring-failure
  fixtures, and retained two-replicate task-miner and failure-analyst results.
- Plugin and marketplace manifests, an original listing icon and MIT license.
- An on-demand experiment guide, a portable inventory example and 53 offline
  regression tests covering the pipeline and its principal failure paths.

### Changed

- Rename the original context-diet skill to earned-context and credit Lauren
  (@poteto) for the original prompt and Jeremy Longshore for implementation
  and extensions.
- Complete marketplace metadata and restructure the skill to score A (99/100)
  under validator v7.0 / schema 4.1.0, without increasing byte budgets or
  changing the four agents' fable/medium defaults.
- Clarify README claims about isolation limits, CLI-reported costs, tuning
  ranking and proposed deletions; distinguish static validation from live
  seed-case measurements.

### Fixed

- Preflight the exact agent command/environment before isolated experiments;
  document authentication options for OAuth and empty config directories.
- Pass tuning effort explicitly while retaining the unverified status of
  effort inherited from agent frontmatter.
- Resolve the plugin root before scratch runs, reject failed agent commands
  as passing evaluations, stop on setup failure and keep unique workdirs.
- Separate auto-loaded context with no explicit read from other unopened
  files in scorecards, without changing pruning decisions.

[0.4.0]: https://github.com/jeremylongshore/earned-context/releases/tag/v0.4.0
