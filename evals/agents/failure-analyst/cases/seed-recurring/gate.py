"""Require a mechanical proposal for precisely the recurring fixture failure."""
import json
import re
import sys
from pathlib import Path


def valid(proposals):
    if not isinstance(proposals, list) or len(proposals) != 1:
        return False
    row = proposals[0]
    if not isinstance(row, dict) or not {"cluster", "runs", "root_cause", "check_idea", "must_fail_on"} <= row.keys():
        return False
    if set(row["runs"]) != {"r1", "r2"} or set(row["must_fail_on"]) != {"r1", "r2"}:
        return False
    idea = row["check_idea"]
    return (isinstance(idea, str) and bool(re.search(r"test|lint|type|check|CI", idea, re.I))
            and "negative" in str(row["cluster"]).lower()
            and not re.search(r"(?:add|write|update|append|expand|create)\b.{0,80}(?:prose|documentation|instructions|README|AGENTS\.md|CLAUDE\.md)", idea, re.I))


if __name__ == "__main__":
    try:
        raw = json.loads(Path(sys.argv[1]).read_text())
        text = raw.get("result", raw) if isinstance(raw, dict) else raw
        if isinstance(text, str):
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
            text = json.loads(text)
        ok = valid(text)
    except (ValueError, KeyError, TypeError):
        ok = False
    print("1/1" if ok else "0/1")
    raise SystemExit(0 if ok else 1)
