import json
import importlib.util
from pathlib import Path
import subprocess
import sys

import pytest
import mine_tasks
import tune_agents

ROOT = Path(__file__).parents[1]


def test_custom_setup_replaces_single_commit_init(tmp_path):
    case = tmp_path / "case"
    case.mkdir()
    (case / "case.json").write_text(json.dumps({
        "setup": 'test ! -e .git && printf setup > marker', "prompt": "check",
        "gate": 'test ! -e .git && test "$(cat marker)" = setup && echo 1/1'}))
    row = tune_agents.run_case(ROOT, "task-miner", case, "fable", "medium",
                               f"{sys.executable} -c 'print(123)'")
    assert row["frac"] == 1


def test_failed_setup_never_starts_agent(tmp_path):
    (tmp_path / "case.json").write_text(json.dumps({"setup": "exit 7", "prompt": "x", "gate": "echo 1/1"}))
    with pytest.raises(RuntimeError, match="setup failed"):
        tune_agents.run_case(ROOT, "task-miner", tmp_path, "fable", "medium", "this-command-must-not-run")


def test_relative_plugin_root_and_agent_failure_are_not_false_passes(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    (tmp_path / "case.json").write_text(json.dumps({"prompt":"check", "gate":"echo 1/1"}))
    cmd = f'''{sys.executable} -c "from pathlib import Path; assert Path('{{root}}/.claude-plugin/plugin.json').is_file()"'''
    row = tune_agents.run_case(Path('.'), 'task-miner', tmp_path, 'fable', 'medium', cmd)
    assert row['frac'] == 1
    row = tune_agents.run_case(ROOT, 'task-miner', tmp_path, 'fable', 'medium', f'{sys.executable} -c "exit(3)"')
    assert row['agent_exit'] == 3 and row['frac'] == 0


def test_task_miner_seed_gate_is_calibrated(tmp_path):
    case = ROOT / "evals/agents/task-miner/cases/seed-history"
    scripts = ROOT / "skills/earned-context/scripts"
    subprocess.run(["bash", str(case / "setup.sh"), str(tmp_path), str(scripts)], check=True, capture_output=True)
    repo = tmp_path / "repo"
    assert subprocess.check_output(["git", "rev-list", "--count", "HEAD"], cwd=repo, text=True).strip() == "5"
    candidates = mine_tasks.candidates(repo, "HEAD", 10)
    assert len(candidates) == 1
    out = tmp_path / "out"
    (out / "task.patch").write_text(mine_tasks.emit(repo, candidates[0]["sha"], "HEAD"))
    probe = out / "probe.sh"
    probe.write_text("python - <<'PY'\nfrom src.orders import refund_credit\n"
                     "order={'quantity':3,'unit_price':4}\nassert refund_credit(order,2)['credit']==8\n"
                     "assert 'refunded' not in order\ntry:\n refund_credit(order,-1)\n"
                     "except ValueError:\n pass\nelse:\n raise AssertionError('negative')\nPY\n")
    plan = {"text_under_test":["CLAUDE.md","docs/**"],"conditions":{"A":{"keep":["**"]}},
            "order":["A"],"replicates":3,"scoring":{},"prune_rule":{"statistic":"median","margin":2},
            "tasks":[{"id":"refund","setup_patch":str(out/'task.patch'),"probe_cmd":f'bash "{probe}"'}]}
    (out / "prereg.json").write_text(json.dumps(plan))
    good = subprocess.run(["bash", str(case / "gate.sh"), str(tmp_path), str(scripts)],capture_output=True,text=True)
    assert good.returncode == 0, good.stdout + good.stderr
    probe.write_text("true\n")
    bad = subprocess.run(["bash", str(case / "gate.sh"), str(tmp_path), str(scripts)],capture_output=True,text=True)
    assert bad.returncode != 0


def test_failure_analyst_gate_rejects_oneoffs_wrong_runs_and_prose():
    path = ROOT / "evals/agents/failure-analyst/cases/seed-recurring/gate.py"
    spec = importlib.util.spec_from_file_location("analyst_gate", path)
    gate = importlib.util.module_from_spec(spec); spec.loader.exec_module(gate)
    row = {"cluster":"negative quantity must be rejected","runs":["r1","r2"],"root_cause":"Missing validation",
           "check_idea":"Add a pytest that rejects negative quantities","must_fail_on":["r1","r2"]}
    assert gate.valid([row])
    assert not gate.valid([{**row,"must_fail_on":["r3"]}])
    assert not gate.valid([{**row,"check_idea":"Add instructions in AGENTS.md"}])
    assert not gate.valid([row,{**row,"cluster":"currency mismatch","runs":["r3"]}])


def test_tuning_does_not_claim_frontmatter_effort_proof(tmp_path):
    case = tmp_path / "evals/agents/example/cases/one"
    (case / "fixture").mkdir(parents=True)
    (case / "fixture/file.txt").write_text("fixture\n")
    (case / "case.json").write_text(json.dumps({"prompt": "Check fixture", "gate": "echo 1/1"}))
    assert tune_agents.main([str(tmp_path), "example", "--grid", "fable:medium", "--dry-run",
                             "--cmd", f"{sys.executable} -c 'print(123)'"]) == 0
    result = json.loads((tmp_path / "evals/agents/example/results.json").read_text())
    assert result["runtime_evidence"] == {"frontmatter_effort": "unverified", "explicit_effort_argument": False}
    assert "--effort {effort}" in tune_agents.DEFAULT_CMD
