#!/usr/bin/env python3
"""Grade each blinded run with a separate judge model. The judge sees only the
task, the rubric, the scrubbed diff and build log — never probe results,
transcripts, conditions or run ids.

usage: judge.py PREREG BLINDED_DIR OUT_JSON

prereg.judge.cmd is a shell command that reads the prompt on stdin and prints
text containing a JSON object {"score": <0..scale>, "rationale": "..."}.
Commands with {prompt} receive a shell-quoted prompt argument instead of stdin.
Optional judge.env overrides process environment without storing credentials.
Example: "claude -p --model claude-sonnet-5-5 --output-format text"
Use a different model than the agent under test.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from common import PreregError, dump, load_prereg

PROMPT = """You are grading one anonymous code change against a rubric.
You do not know who or what produced it. Grade only what is in front of you.

## Task given to the author
{task}

## Rubric (max {scale} points)
{rubric}

## Diff
```diff
{diff}
```

## Build log (tail)
```
{build}
```

Reply with ONLY a JSON object: {{"score": <number 0..{scale}>, "rationale": "<= 3 sentences"}}"""


def parse_score(text: str, scale: float) -> dict:
    for m in reversed(list(re.finditer(r"\{[^{}]*\"score\"[^{}]*\}", text, re.S))):
        try:
            obj = json.loads(m.group(0))
            s = float(obj["score"])
            if 0 <= s <= scale:
                return {"score": s, "rationale": str(obj.get("rationale", ""))[:500]}
        except (ValueError, KeyError, TypeError):
            continue
    raise ValueError(f"no valid score in judge output: {text[:200]!r}")


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        pr = load_prereg(Path(argv[0]))
    except PreregError as e:
        print(f"PREREG ERROR: {e}", file=sys.stderr)
        return 1
    return grade(pr, Path(argv[1]), Path(argv[2]))


def invoke(config: dict, prompt: str):
    template = config["cmd"]
    values = {"prompt": prompt, "model": config.get("model", "")}
    cmd = re.sub(r"\{(prompt|model)\}", lambda m: shlex.quote(values[m[1]]), template)
    proc = subprocess.run(cmd, shell=True,
                          input=None if "{prompt}" in template else prompt,
                          env={**os.environ, **config.get("env", {})},
                          capture_output=True, text=True, timeout=config.get("timeout_s", 600))
    if proc.returncode:
        raise ValueError(f"judge command failed (exit {proc.returncode}); check command and authentication")
    return proc


def grade(pr: dict, blinded: Path, out: Path) -> int:
    """Grade loaded-plan runs; production CLI still requires the original lock."""
    scale = pr["scoring"].get("scale", 10)
    rubric = Path(pr["scoring"]["rubric_file"]).read_text()
    results = json.loads(out.read_text()) if out.exists() else {}
    for d in sorted(p for p in blinded.iterdir() if p.is_dir()):
        if d.name in results:
            continue
        build = (d / "build.log").read_text()[-4000:] if (d / "build.log").exists() else "(none)"
        prompt = PROMPT.format(task=(d / "task.md").read_text(), rubric=rubric, scale=scale,
                               diff=(d / "diff.patch").read_text()[:60000] or "(empty diff)", build=build)
        last_err = None
        for _ in range(3):
            try:
                proc = invoke(pr["judge"], prompt)
                results[d.name] = parse_score(proc.stdout, scale)
                break
            except ValueError as e:
                last_err = e
        else:
            print(f"judge failed on {d.name}: {last_err}", file=sys.stderr)
            return 1
        dump(results, out)  # checkpoint after each item
        print(f"{d.name}: {results[d.name]['score']}")
    # Re-grade a deterministic subset to measure judge noise (score.py compares it to the margin).
    frac = pr["scoring"].get("judge_repeat_frac", 0.2)
    ids = sorted(results, key=lambda b: hashlib.sha256(b.encode()).hexdigest())
    n = max(1, round(frac * len(ids))) if frac > 0 and ids else 0
    rep_path = out.with_name(out.stem + ".repeat.json")
    repeat = json.loads(rep_path.read_text()) if rep_path.exists() else {}
    for bid in ids[:n]:
        if bid in repeat:
            continue
        d = blinded / bid
        build = (d / "build.log").read_text()[-4000:] if (d / "build.log").exists() else "(none)"
        prompt = PROMPT.format(task=(d / "task.md").read_text(), rubric=rubric, scale=scale,
                               diff=(d / "diff.patch").read_text()[:60000] or "(empty diff)", build=build)
        try:
            proc = invoke(pr["judge"], prompt)
            repeat[bid] = parse_score(proc.stdout, scale)
        except ValueError as e:
            print(f"judge repeat failed on {bid}: {e}", file=sys.stderr)
            return 1
        dump(repeat, rep_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
