import json
import sys
from pathlib import Path

import blind
import conditions
import judge
import leak_audit
import prereg
import run
import score

HERE = Path(__file__).parent


def test_full_pipeline(repo, tmp_path):
    abl = tmp_path / "ablation"
    (abl / "probes").mkdir(parents=True)
    (abl / "task.md").write_text("Add a refund function.")
    (abl / "rubric.md").write_text("10 points if correct.")
    (abl / "probes" / "probe.sh").write_text('grep -q "def refund" src/app.py && echo 1/1 || echo 0/1\n')
    pr = {
        "text_under_test": ["AGENTS.md", "CLAUDE.md", "docs/**", "skills/**"],
        "conditions": {"A": {"keep": ["**"]}, "B": {"keep": ["CLAUDE.md", "docs/domain/**"]},
                       "C": {"keep": ["CLAUDE.md"]}},
        "order": ["C", "B", "A"],
        "tasks": [{"id": "t1", "prompt_file": str(abl / "task.md"),
                   "probe_cmd": 'bash "$PROBE_DIR/probe.sh"', "probe_dir": str(abl / "probes"),
                   "exercises": ["AGENTS.md", "skills/**", "docs/domain/**"]}],
        "replicates": 3,
        "agent": {"cmd": f"{sys.executable} {HERE / 'fake_agent.py'}", "timeout_s": 60, "model": "agent-x",
                  "parallel": 3},
        "judge": {"cmd": f"{sys.executable} {HERE / 'fake_judge.py'}", "model": "judge-y"},
        "scoring": {"rubric_file": str(abl / "rubric.md"), "scale": 10, "judge_weight": 0.5, "probe_weight": 0.5},
        "prune_rule": {"statistic": "median", "margin": 2.0},
    }
    p = abl / "prereg.json"
    p.write_text(json.dumps(pr))
    assert prereg.main(["lock", str(p)]) == 0
    assert conditions.main([str(p), str(repo), "HEAD", str(abl / "conds")]) == 0
    assert not (abl / "conds" / "C" / "docs").exists()
    assert (abl / "conds" / "B" / "docs/domain/orders.md").exists()
    assert not (abl / "conds" / "B" / "AGENTS.md").exists()

    assert run.main([str(p), str(abl / "conds"), str(abl / "runs")]) == 0
    assert len(list((abl / "runs").glob("*/meta.json"))) == 9
    assert leak_audit.main([str(p), str(abl / "runs"), "--out", str(abl / "leaks.json")]) == 0
    assert blind.main([str(p), str(abl / "runs"), str(abl / "blinded"), str(abl / "key.json")]) == 0
    for d in (abl / "blinded").iterdir():
        assert {x.name for x in d.iterdir()} <= {"diff.patch", "build.log", "task.md"}
    assert judge.main([str(p), str(abl / "blinded"), str(abl / "judge.json")]) == 0
    assert score.main([str(p), str(abl / "key.json"), str(abl / "judge.json"), str(abl / "leaks.json"),
                       str(abl / "conds" / "manifest.json"), str(abl / "report")]) == 0

    v = json.loads((abl / "report" / "verdict.json").read_text())
    # B (domain doc) beats C by 2 -> earns; A adds AGENTS.md + skills + arch doc but no gain -> dropped.
    assert v["winner"] == "B"
    assert "AGENTS.md" in v["delete"] and "skills/foo/SKILL.md" in v["delete"]
    assert "skills/foo/SKILL.md" in v["skills_never_opened"]["A"]
    assert "docs/arch.md" in v["never_opened"]["A"]
    # no task exercises docs/arch.md, so it is reported untested rather than deleted
    assert "docs/arch.md" in v["untested"] and "docs/arch.md" not in v["delete"]
    assert v["judge_noise"] == 0


def make_setup(repo, tmp_path):
    """Same experiment, driven end to end by the ablate.py orchestrator."""
    abl = tmp_path / "ablation"
    (abl / "probes").mkdir(parents=True)
    (abl / "task.md").write_text("Add a refund function.")
    (abl / "rubric.md").write_text("10 points if correct.")
    (abl / "probes" / "probe.sh").write_text('grep -q "def refund" src/app.py && echo 1/1 || echo 0/1\n')
    # setup patch: start from a tree where refund() is absent (BASE has a stub solution)
    (repo / "src/app.py").write_text((repo / "src/app.py").read_text() + "\ndef refund(o):\n    return o\n")
    from conftest import git
    git(repo, "commit", "-qam", "solution")
    patch = abl / "t1.patch"
    patch.write_text("--- a/src/app.py\n+++ b/src/app.py\n@@ -1,5 +1,2 @@\n def parse_order(x):\n     return x\n"
                     "-\n-def refund(o):\n-    return o\n")
    pr = {
        "text_under_test": ["AGENTS.md", "CLAUDE.md", "docs/**", "skills/**"],
        "conditions": {"A": {"keep": ["**"]}, "B": {"keep": ["CLAUDE.md", "docs/domain/**"]},
                       "C": {"keep": ["CLAUDE.md"]}},
        "order": ["C", "B", "A"],
        "tasks": [{"id": "t1", "prompt_file": str(abl / "task.md"), "setup_patch": str(patch),
                   "probe_cmd": 'bash "$PROBE_DIR/probe.sh"', "probe_dir": str(abl / "probes"),
                   "exercises": ["AGENTS.md", "skills/**", "docs/domain/**"]}],
        "replicates": 3,
        "agent": {"cmd": f"{sys.executable} {HERE / 'fake_agent.py'}", "model": "agent-x", "parallel": 2},
        "judge": {"cmd": f"{sys.executable} {HERE / 'fake_judge.py'}", "model": "judge-y"},
        "scoring": {"rubric_file": str(abl / "rubric.md"), "scale": 10, "judge_weight": 0.5, "probe_weight": 0.5},
        "prune_rule": {"statistic": "median", "margin": 2.0},
        "budget": {"max_agent_runs": 9},
    }
    p = abl / "prereg.json"
    p.write_text(json.dumps(pr))
    assert prereg.main(["lock", str(p)]) == 0
    return abl, p


def test_ablate_orchestrator_end_to_end(repo, tmp_path):
    import ablate
    abl, p = make_setup(repo, tmp_path)
    assert ablate.main([str(p), str(repo), "HEAD", str(abl / "w")]) == 0
    v = json.loads((abl / "w/report/verdict.json").read_text())
    assert v["winner"] == "B"
    cal = (abl / "w/calibration.json").read_text()
    assert '"frac": 1.0' in cal and '"frac": 0.0' in cal  # passes solved, fails unsolved


def test_ablate_detects_tampering(repo, tmp_path):
    import ablate
    abl, p = make_setup(repo, tmp_path)
    w = abl / "w"
    assert ablate.main([str(p), str(repo), "HEAD", str(w), "--until", "judge"]) == 0
    j = json.loads((w / "judge.json").read_text())
    first = next(iter(j))
    j[first]["score"] = 10  # someone "fixes" a grade after peeking
    (w / "judge.json").write_text(json.dumps(j))
    assert ablate.main([str(p), str(repo), "HEAD", str(w)]) == 1
    assert not (w / "report").exists()


def test_ablate_enforces_budget(repo, tmp_path):
    import ablate
    abl, p = make_setup(repo, tmp_path)
    pr = json.loads(p.read_text()); pr["budget"]["max_agent_runs"] = 3
    p.write_text(json.dumps(pr)); p.with_suffix(".json.lock").unlink()
    assert prereg.main(["lock", str(p)]) == 0
    assert ablate.main([str(p), str(repo), "HEAD", str(abl / "w")]) == 1
    assert not (abl / "w/runs").exists() or not any((abl / "w/runs").iterdir())


def test_plan_change_after_lock_blocks_scoring(repo, tmp_path):
    p = tmp_path / "prereg.json"
    p.write_text((Path(__file__).parents[1] / "skills/context-diet/templates/prereg.example.json").read_text())
    assert prereg.main(["lock", str(p)]) == 0
    p.write_text(p.read_text().replace('"median"', '"mean"'))
    assert conditions.main([str(p), str(repo), "HEAD", str(tmp_path / "c")]) == 1
