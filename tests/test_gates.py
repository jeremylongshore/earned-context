import json
import subprocess
from pathlib import Path

import cluster_failures
import common
import mine_tasks
import prove_check
import tune_agents
import validate_claims
from conftest import git

ROOT = Path(__file__).parents[1]
CASE = ROOT / "evals/agents/claim-auditor/cases/seed-python"


def test_prove_check_requires_pass_then_fail(repo, tmp_path):
    check = "! grep -rn 'print(' src/"
    good = ("--- a/src/app.py\n+++ b/src/app.py\n@@ -1,2 +1,3 @@\n def parse_order(x):\n+    print(x)\n"
            "     return x\n")
    assert prove_check.prove(repo, check, good, [])["proven"]
    # a check that never fails proves nothing
    assert not prove_check.prove(repo, "true", good, [])["proven"]
    # a check that already fails proves nothing
    assert not prove_check.prove(repo, "false", good, [])["proven"]
    # the violation may not edit the check's own machinery
    cheat = "--- a/.github/workflows/ci.yml\n+++ b/.github/workflows/ci.yml\n@@ -0,0 +1 @@\n+x\n"
    r = prove_check.prove(repo, check, cheat, [])
    assert not r["proven"] and "protected" in r["reason"]


def test_validate_claims_gold_case(tmp_path):
    fx = tmp_path / "fx"
    subprocess.run(["cp", "-r", str(CASE / "fixture"), str(fx)], check=True)
    git(fx, "init", "-q"); git(fx, "add", "-A"); git(fx, "commit", "-qm", "x")
    import inventory
    inventory.main([str(fx), "--out", str(tmp_path / "inv.json")])
    gold = json.loads((CASE / "gold.json").read_text())
    perfect = [{**g, "evidence": "src/orders.py:1", "check_idea": "test", "why": "intent"} for g in gold]
    (tmp_path / "v.json").write_text(json.dumps(perfect))
    assert validate_claims.main([str(tmp_path / "inv.json"), str(tmp_path / "v.json"), str(fx),
                                 "--gold", str(CASE / "gold.json")]) == 0
    # restates without real evidence is rejected
    bad = [dict(p) for p in perfect]
    bad[0]["evidence"] = "src/orders.py:7"   # line about ValueError, not MAX_ITEMS
    (tmp_path / "v.json").write_text(json.dumps(bad))
    assert validate_claims.main([str(tmp_path / "inv.json"), str(tmp_path / "v.json"), str(fx)]) == 1
    # a missing verdict is rejected
    (tmp_path / "v.json").write_text(json.dumps(perfect[1:]))
    assert validate_claims.main([str(tmp_path / "inv.json"), str(tmp_path / "v.json"), str(fx)]) == 1


def test_mine_tasks_list_and_emit(repo, tmp_path):
    (repo / "src/refund.py").write_text("".join(f"def r{i}(o):\n    return dict(o)\n" for i in range(8)))
    (repo / "tests").mkdir()
    (repo / "tests/test_refund.py").write_text("from src.refund import r0\n\ndef test_r0():\n    assert r0({}) == {}\n")
    (repo / "AGENTS.md").write_text((repo / "AGENTS.md").read_text() + "- refunds copy orders\n")
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "add refunds")
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    git(repo, "commit", "--allow-empty", "-qm", "later")
    cands = mine_tasks.candidates(repo, "HEAD", 50)
    assert [c["sha"] for c in cands] == [sha]
    patch = mine_tasks.emit(repo, sha, "HEAD")
    assert "src/refund.py" in patch and "tests/test_refund.py" in patch
    assert "AGENTS.md" not in patch  # agent-facing text is never part of the task setup


def test_setup_patch_touching_text_is_rejected(tmp_path):
    pr = json.loads((ROOT / "skills/earned-context/templates/prereg.example.json").read_text())
    patch = tmp_path / "t.patch"
    patch.write_text("--- a/AGENTS.md\n+++ b/AGENTS.md\n@@ -1 +1 @@\n-a\n+b\n")
    pr["tasks"][0]["setup_patch"] = str(patch)
    (tmp_path / "p.json").write_text(json.dumps(pr))
    try:
        common.load_prereg(tmp_path / "p.json", require_lock=False)
        assert False
    except common.PreregError as e:
        assert "text under test" in str(e)


def test_judge_must_differ_from_agent(tmp_path):
    pr = json.loads((ROOT / "skills/earned-context/templates/prereg.example.json").read_text())
    pr["judge"]["model"] = pr["agent"]["model"]
    (tmp_path / "p.json").write_text(json.dumps(pr))
    try:
        common.load_prereg(tmp_path / "p.json", require_lock=False)
        assert False
    except common.PreregError as e:
        assert "differ" in str(e)


def test_coverage_splits_untested():
    cov, un = common.coverage(["docs/domain/a.md", "docs/ops/deploy.md"], [{"exercises": ["docs/domain/**"]}])
    assert cov == ["docs/domain/a.md"] and un == ["docs/ops/deploy.md"]


def test_cluster_failures(tmp_path):
    abl = tmp_path
    key, judge = {}, {}
    for i, (cond, fail, score) in enumerate([("A", "empty input", 3), ("B", "empty input", 4), ("C", "", 9)]):
        rd = abl / "runs" / f"r{i}"
        rd.mkdir(parents=True)
        (rd / "probe.log").write_text(f"FAIL: {fail}\n0/1\n" if fail else "1/1\n")
        key[f"b{i}"] = {"run": f"r{i}", "task": "t1", "condition": cond}
        judge[f"b{i}"] = {"score": score, "rationale": "Missing tests for empty input."}
    (abl / "key.json").write_text(json.dumps(key))
    (abl / "judge.json").write_text(json.dumps(judge))
    out = cluster_failures.cluster(abl, 2)
    rec = [c for c in out["recurring"] if c["kind"] == "probe"]
    assert rec and rec[0]["signature"] == "empty input" and rec[0]["conditions"] == ["A", "B"]


def test_tune_picks_cheapest_within_margin(tmp_path, monkeypatch):
    root = tmp_path / "plugin"
    (root / "agents").mkdir(parents=True)
    (root / "agents/x.md").write_text("---\nname: x\nmodel: fable\neffort: medium\n---\nbody\n")
    case = root / "evals/agents/x/cases/c1"
    case.mkdir(parents=True)
    (case / "case.json").write_text(json.dumps({"prompt": "p", "gate": "true"}))
    (root / "evals/agents/settings.json").write_text(json.dumps({"x": {"model": "fable", "effort": "medium"}}))
    scores = {"haiku:medium": 0.5, "sonnet:medium": 0.92, "fable:medium": 1.0}
    monkeypatch.setattr(tune_agents, "run_case", lambda root, a, c, m, e, t, k=None: {"frac": scores[f"{m}:{e}"]})
    assert tune_agents.main([str(root), "x", "--grid", ",".join(scores), "--margin", "0.1"]) == 0
    assert json.loads((root / "evals/agents/settings.json").read_text())["x"]["model"] == "sonnet"
    assert "model: sonnet" in (root / "agents/x.md").read_text()


def test_fill_in_keeps_json_braces():
    out = tune_agents.fill_in('write {"check": "<cmd>"} to {workdir}/x', {"workdir": "/w"})
    assert out == 'write {"check": "<cmd>"} to /w/x'
