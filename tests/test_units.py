import json

import pytest

import agent_text_lint
import blind
import common
import inventory
import judge
import leak_audit
import prereg


def test_matches_globs():
    assert common.matches("docs/domain/x.md", ["docs/**"])
    assert common.matches("docs", ["docs/**"])
    assert not common.matches("src/docs.py", ["docs/**"])
    # regression: dot-directories must match (lstrip("./") used to eat the dot)
    assert common.matches(".cursor/rules/a.mdc", [".cursor/rules/**"])
    assert common.matches("./.github/workflows/ci.yml", [".github/**"])
    assert common.matches("docs/a.md", ["docs/**/*.md"])


@pytest.mark.parametrize("scores,winner", [
    ({"C": [5, 5, 5], "B": [6, 6, 6], "A": [9, 9, 9]}, "A"),   # A beats C by 4 (B didn't earn, A did vs C)
    ({"C": [5, 5, 5], "B": [6.9, 7, 7], "A": [8, 8, 8]}, "B"),  # B +2 earns, A +1 vs B doesn't
    ({"C": [7, 7, 7], "B": [8, 8, 8], "A": [6, 6, 6]}, "C"),    # extra text hurts
])
def test_prune_rule(scores, winner):
    v = common.apply_prune_rule(scores, ["C", "B", "A"], {"statistic": "median", "margin": 2})
    assert v["winner"] == winner


def test_classify():
    idx = "def parse_order(x): pass"
    assert inventory.classify("Never use `print(` in library code.", idx) == "enforceable"
    assert inventory.classify("`parse_order` returns its input.", idx) == "restates"
    assert inventory.classify("Prefer clarity when the trade-off is unclear.", idx) == "judgment"


def test_inventory(repo, tmp_path):
    out = tmp_path / "inv.json"
    assert inventory.main([str(repo), "--out", str(out), "--md", str(tmp_path / "inv.md")]) == 0
    inv = json.loads(out.read_text())
    paths = {f["path"] for f in inv["files"]}
    assert {"AGENTS.md", "CLAUDE.md", "docs/domain/orders.md", "skills/foo/SKILL.md"} <= paths
    assert "src/app.py" not in paths
    assert inv["claim_hints"]["enforceable"] >= 2


def write_prereg(tmp_path, **over):
    pr = json.loads((common.Path(__file__).parents[1] / "skills/earned-context/templates/prereg.example.json").read_text())
    pr.update(over)
    p = tmp_path / "prereg.json"
    p.write_text(json.dumps(pr))
    return p


def test_prereg_lock_detects_tampering(tmp_path):
    p = write_prereg(tmp_path)
    with pytest.raises(common.PreregError):
        common.load_prereg(p)  # not locked
    assert prereg.main(["lock", str(p)]) == 0
    assert prereg.main(["verify", str(p)]) == 0
    p.write_text(p.read_text().replace('"margin": 2.0', '"margin": 0.5'))
    assert prereg.main(["verify", str(p)]) == 1
    assert prereg.main(["lock", str(p)]) == 1  # cannot re-lock a changed plan


def test_prereg_rejects_two_replicates(tmp_path):
    p = write_prereg(tmp_path, replicates=2)
    assert prereg.main(["lock", str(p)]) == 1


def test_blind_strips_identity():
    patch = ("diff --git a/AGENTS.md b/AGENTS.md\nindex 1a2b3c4..5d6e7f8 100644\n--- a/AGENTS.md\n+++ b/AGENTS.md\n@@ -1 +1 @@\n-x\n+y\n"
             "diff --git a/src/a.py b/src/a.py\nindex 1a2b3c4..5d6e7f8 100644\n--- a/src/a.py\n+++ b/src/a.py\n"
             "@@ -1 +1 @@\n-# cond-A on branch feat/cond-a at 9f8e7d6c5b\n+x = 1234567\n+if condition: pass\n")
    kept, dropped = blind.blind_patch(patch, ["AGENTS.md"])
    assert dropped == ["AGENTS.md"]
    out = blind.scrub(kept, ["A", "B", "C"], "/tmp/w/abc")
    assert "9f8e7d6c5b" not in out and "1a2b3c4" not in out and "cond-A" not in out and "feat/cond-a" not in out
    assert "1234567" in out and "if condition: pass" in out  # code content preserved


def test_judge_parse():
    assert judge.parse_score('blah {"score": 7, "rationale": "ok"}', 10)["score"] == 7
    with pytest.raises(ValueError):
        judge.parse_score('{"score": 70}', 10)


def test_leak_audit_tool_parsing(tmp_path):
    rd = tmp_path / "r1"
    rd.mkdir()
    work = "/tmp/w/abc123"
    events = [
        {"type": "system", "subtype": "init", "tools": ["Read"], "skills": ["foo"]},
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Read", "input": {"file_path": f"{work}/docs/domain/orders.md"}},
            {"type": "tool_use", "name": "Bash", "input": {"command": "cat AGENTS.md && git log -p"}},
            {"type": "tool_use", "name": "Read", "input": {"file_path": "/home/me/other-run/AGENTS.md"}},
            {"type": "tool_use", "name": "Skill", "input": {"skill": "foo"}},
        ]}},
    ]
    (rd / "transcript.jsonl").write_text("\n".join(map(json.dumps, events)))
    (rd / "meta.json").write_text(json.dumps({"condition": "A", "task": "t", "replicate": 0, "workdir": work}))
    r = leak_audit.audit_run(rd, ["AGENTS.md", "docs/**"], [])
    assert set(r["opened"]) >= {"docs/domain/orders.md", "AGENTS.md", "skill:foo"}
    assert any("git-history" in l for l in r["leaks"])
    assert any("outside workdir" in l for l in r["leaks"])


def test_agent_text_lint(repo):
    (repo / ".earned-context.json").write_text(json.dumps({"budgets": {"CLAUDE.md": 5}, "enforceable": "error"}))
    assert agent_text_lint.main([str(repo)]) == 1
    (repo / ".earned-context.json").write_text(json.dumps({"budgets": {}, "enforceable": "off"}))
    (repo / "CLAUDE.md").write_text("Outputs go to `out/report.md`; print `passed/total`; see `verdict.json`.\n")
    # still fails: docs/arch.md references src/missing.py (generated/prose tokens above are fine)
    assert agent_text_lint.main([str(repo)]) == 1
    (repo / "src/missing.py").write_text("")
    from conftest import git
    git(repo, "add", "-A")
    assert agent_text_lint.main([str(repo)]) == 0
