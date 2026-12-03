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
                   "probe_cmd": 'bash "$PROBE_DIR/probe.sh"', "probe_dir": str(abl / "probes")}],
        "replicates": 3,
        "agent": {"cmd": f"{sys.executable} {HERE / 'fake_agent.py'}", "timeout_s": 60},
        "judge": {"cmd": f"{sys.executable} {HERE / 'fake_judge.py'}"},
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


def test_plan_change_after_lock_blocks_scoring(repo, tmp_path):
    p = tmp_path / "prereg.json"
    p.write_text((Path(__file__).parents[1] / "skills/context-diet/templates/prereg.example.json").read_text())
    assert prereg.main(["lock", str(p)]) == 0
    p.write_text(p.read_text().replace('"median"', '"mean"'))
    assert conditions.main([str(p), str(repo), "HEAD", str(tmp_path / "c")]) == 1
