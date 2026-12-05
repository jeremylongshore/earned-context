"""Deterministic stand-in for an agent CLI: emits stream-json, reads docs if
present, writes a solution whose quality depends on which docs exist."""
import json
import os
import sys

sys.stdin.read() if "--prompt-arg" not in sys.argv else sys.argv[-1]
ev = [{"type": "system", "subtype": "init", "tools": ["Read", "Bash"], "skills": []}]
uses = [{"type": "tool_use", "name": "Read", "input": {"file_path": os.path.join(os.getcwd(), "CLAUDE.md")}}]
domain = os.path.exists("docs/domain/orders.md")
if domain:
    uses.append({"type": "tool_use", "name": "Read", "input": {"file_path": "docs/domain/orders.md"}})
ev.append({"type": "assistant", "message": {"content": uses}})
with open("src/app.py", "a") as f:
    f.write("\ndef refund(order):\n    return dict(order)  # %s\n" % ("immutable-copy" if domain else "mutates"))
if os.path.exists("docs/domain/refunds.md"):
    with open("src/app.py", "a") as f:
        f.write("# refund-aware\n")
if os.path.exists("AGENTS.md"):
    with open("AGENTS.md", "a") as f:
        f.write("\nagent touched this\n")
if "--cursor" in sys.argv:
    cursor = [ev[0]]
    for block in uses:
        cursor.append({"type": "tool_call", "subtype": "started", "tool_call": {
            "tool": {"case": "readToolCall", "value": {"args": {"path": block["input"]["file_path"]}}}}})
    ev = cursor
print("\n".join(map(json.dumps, ev)))
