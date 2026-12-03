import json
import sys

import tune_agents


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
