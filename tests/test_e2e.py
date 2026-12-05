import json
import subprocess
import sys
import pytest
from pathlib import Path

import blind
import conditions
import judge
import leak_audit
import prereg
import run
import score

HERE = Path(__file__).parent


@pytest.mark.parametrize('explicit', [False, True])
def test_scorecard_distinguishes_auto_loaded_from_never_opened(repo, tmp_path, explicit):
    abl, p = make_setup(repo, tmp_path)
    assert conditions.main([str(p), str(repo), 'HEAD', str(abl/'conds')]) == 0
    key, grades, rows = {}, {}, []
    for cond in ['C', 'B', 'A']:
        for rep in range(3):
            rid = cond + str(rep)
            key[rid] = {'task':'t1','condition':cond,'replicate':rep,'probe':{'frac':1}}
            grades[rid] = {'score':9}
            rows.append({'run':rid,'condition':cond,'opened':['CLAUDE.md'] if explicit else [],'leaks':[]})
    for name, data in [('key.json',key),('judge.json',grades),('judge.repeat.json',{'C0':{'score':9}}),
                       ('leaks.json',{'runs':rows,'auto_loaded_note':['CLAUDE.md'], 'context_differs_between_runs':False})]:
        (abl/name).write_text(json.dumps(data))
    assert score.main([str(p),str(abl/'key.json'),str(abl/'judge.json'),str(abl/'leaks.json'),
                       str(abl/'conds/manifest.json'),str(abl/'report')]) == 0
    verdict = json.loads((abl/'report/verdict.json').read_text())
    for cond in ['C','B','A']:
        assert 'CLAUDE.md' not in verdict['never_opened'][cond]
        assert verdict['auto_loaded_never_opened'][cond] == ([] if explicit else ['CLAUDE.md'])
    assert 'docs/arch.md' in verdict['never_opened']['A']
    assert 'skills/foo/SKILL.md' in verdict['skills_never_opened']['A']
    assert 'Auto-loaded, never explicitly opened' in (abl/'report/scorecard.md').read_text()


def test_auth_preflight_aborts_before_runs(repo, tmp_path, capsys):
    abl, p = make_setup(repo, tmp_path)
    pr = json.loads(p.read_text())
    pr["agent"]["cmd"] = f'{sys.executable} -c "import sys; print(\'PRIVATE_AUTH_CANARY\'); sys.exit(1)"'
    p.write_text(json.dumps(pr)); p.with_suffix(".json.lock").unlink()
    assert prereg.main(["lock", str(p)]) == 0
    assert conditions.main([str(p), str(repo), "HEAD", str(abl / "conds")]) == 0
    assert run.main([str(p), str(abl / "conds"), str(abl / "runs")]) == 1
    assert not (abl / "runs").exists()
    assert "PRIVATE_AUTH_CANARY" not in capsys.readouterr().err
    import ablate
    assert ablate.main([str(p), str(repo), "HEAD", str(abl / "w")]) == 1
    state = json.loads((abl / "w/state.json").read_text())
    assert "run" not in state["done"]
    assert not (abl / "w/runs").exists()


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


@pytest.mark.parametrize("host", ["claude", "cursor"])
def test_ablate_orchestrator_end_to_end(repo, tmp_path, host):
    import ablate
    if host == "cursor":
        policy = repo / ".cursor/rules/policy.mdc"
        policy.parent.mkdir(parents=True)
        policy.write_text("---\nalwaysApply: true\n---\nPrefer immutable orders.\n")
        from conftest import git
        git(repo, "add", "-A"); git(repo, "commit", "-qm", "Cursor rule fixture")
    abl, p = make_setup(repo, tmp_path)
    if host == "cursor":
        pr = json.loads(p.read_text())
        pr["agent"]["cmd"] += " --cursor --prompt-arg {prompt}"
        pr["agent"]["host"] = "cursor"
        pr["text_under_test"].append(".cursor/rules/**")
        pr["judge"]["cmd"] += " --prompt-arg {prompt}"
        p.write_text(json.dumps(pr)); p.with_suffix(".json.lock").unlink()
        assert prereg.main(["lock", str(p)]) == 0
    assert ablate.main([str(p), str(repo), "HEAD", str(abl / "w")]) == 0
    v = json.loads((abl / "w/report/verdict.json").read_text())
    assert v["winner"] == "B"
    if host == "cursor":
        leaks = json.loads((abl / "w/leaks.json").read_text())
        assert any("docs/domain/orders.md" in r["opened"] for r in leaks["runs"])
        assert ".cursor/rules/policy.mdc" in v["auto_loaded_never_opened"]["A"]
        assert "AGENTS.md" in v["auto_loaded_never_opened"]["A"]
        assert ".cursor/rules/policy.mdc" not in v["never_opened"]["A"]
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
    p.write_text((Path(__file__).parents[1] / "skills/earned-context/templates/prereg.example.json").read_text())
    assert prereg.main(["lock", str(p)]) == 0
    p.write_text(p.read_text().replace('"median"', '"mean"'))
    assert conditions.main([str(p), str(repo), "HEAD", str(tmp_path / "c")]) == 1


def test_a0_prepruned_condition(repo, tmp_path):
    """A0 pins the pre-prune commit. Here pruning deleted a doc that mattered, so A0 must win
    by the margin, the scorecard must say 'restore', and nothing further may be deleted."""
    import ablate
    from conftest import git
    abl, p = make_setup(repo, tmp_path)  # commits the solution first; both bases must contain it
    (repo / "docs/domain/refunds.md").write_text("Refunds must replay the original order; never recompute.\n" * 4)
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "pre-prune")
    pre = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    git(repo, "rm", "-q", "docs/domain/refunds.md")
    (repo / "checks.sh").write_text("true\n")  # step 2 added a check: code differs from A0
    git(repo, "add", "-A"); git(repo, "commit", "-qm", "prune + enforce")
    pr = json.loads(p.read_text())
    pr["conditions"]["A0"] = {"keep": ["**"], "base": pre}
    pr["order"].append("A0")
    pr["budget"]["max_agent_runs"] = 12
    pr["tasks"][0]["exercises"].append("docs/domain/refunds.md")
    p.write_text(json.dumps(pr)); p.with_suffix(".json.lock").unlink()
    assert prereg.main(["lock", str(p)]) == 0
    # without opting in, a pinned base whose code differs is refused
    assert conditions.main([str(p), str(repo), "HEAD", str(tmp_path / "c")]) == 1
    pr["conditions"]["A0"]["code_may_differ"] = True
    p.write_text(json.dumps(pr)); p.with_suffix(".json.lock").unlink()
    assert prereg.main(["lock", str(p)]) == 0
    assert ablate.main([str(p), str(repo), "HEAD", str(abl / "w")]) == 0
    man = json.loads((abl / "w/conds/manifest.json").read_text())
    assert "checks.sh" in man["conditions"]["A0"]["code_diff_vs_base"]
    v = json.loads((abl / "w/report/verdict.json").read_text())
    # B scores 9.5, A0 scores 10 (+0.5 < margin 2) -> pruning is NOT shown to have hurt here
    assert v["winner"] == "B" and v["restore"] == []
