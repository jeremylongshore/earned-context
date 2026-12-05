import json
import sys

p = sys.argv[-1] if "--prompt-arg" in sys.argv else sys.stdin.read()
assert "AGENTS.md" not in p.split("## Diff", 1)[1], "text-under-test leaked into judge prompt"
print("thinking... " + json.dumps({"score": 10 if "refund-aware" in p else 9 if "immutable-copy" in p else 5, "rationale": "x"}))
