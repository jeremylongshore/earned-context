"""Cursor packaging and transcript contracts, tested without provider requests."""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

import pytest
import jsonschema

import build_cursor
import inventory
import judge
import leak_audit


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("name", ["plugin", "marketplace"])
def test_cursor_upstream_schema(name):
    schema = json.loads((ROOT / f"tests/fixtures/cursor/{name}.schema.json").read_text())
    data = json.loads((ROOT / f".cursor-plugin/{name}.json").read_text())
    jsonschema.Draft7Validator(schema, format_checker=jsonschema.FormatChecker()).validate(data)


def canonical_copy(dest):
    for name in [".claude-plugin/plugin.json", "evals/agents/settings.json"]:
        p = dest / name
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, p)
    shutil.copytree(ROOT / "agents", dest / "agents")
    return dest


def test_cursor_packaging_is_current_and_resolves():
    assert build_cursor.main(["--root", str(ROOT), "--check"]) == 0
    manifest = json.loads((ROOT / ".cursor-plugin/plugin.json").read_text())
    canonical = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
    assert manifest["version"] == canonical["version"]
    assert manifest["author"]["name"] == canonical["author"]["name"]
    for key in ["skills", "agents", "logo"]:
        path = (ROOT / manifest[key]).resolve()
        assert path.is_relative_to(ROOT) and path.exists()
    adapters = sorted((ROOT / manifest["agents"]).glob("*.md"))
    assert {p.name for p in adapters} == {p.name for p in (ROOT / "agents").glob("*.md")}
    budgets = json.loads((ROOT / ".earned-context.json").read_text())["budgets"]
    loaded = adapters + [ROOT / "skills/earned-context/SKILL.md"]
    loaded += list((ROOT / "skills/earned-context/templates").glob("*.md"))
    assert sum(p.stat().st_size for p in loaded) <= budgets["__total__"]


def test_generation_check_is_nonmutating_and_detects_stale_agents(tmp_path):
    root = canonical_copy(tmp_path)
    assert build_cursor.main(["--root", str(root)]) == 0
    path = root / ".cursor-plugin/agents/enforcer.md"
    path.write_text("stale\n")
    assert build_cursor.main(["--root", str(root), "--check"]) == 1
    assert path.read_text() == "stale\n"
    assert build_cursor.main(["--root", str(root)]) == 0
    (root / ".cursor-plugin/agents/removed-agent.md").write_text("orphan\n")
    assert build_cursor.main(["--root", str(root), "--check"]) == 1


@pytest.mark.parametrize("mismatch", [True, False], ids=["mismatched-settings", "unknown-model"])
def test_generator_never_silently_changes_models(tmp_path, mismatch):
    root = canonical_copy(tmp_path)
    settings = root / "evals/agents/settings.json"
    data = json.loads(settings.read_text())
    data["claim-auditor"]["model"] = "unknown-model"
    settings.write_text(json.dumps(data))
    if not mismatch:
        path = root / "agents/claim-auditor.md"
        path.write_text(path.read_text().replace("model: fable", "model: unknown-model"))
    with pytest.raises((ValueError, KeyError)):
        build_cursor.render(root)


def test_cursor_agent_gate_handles_installed_path_with_spaces(repo, tmp_path):
    root = canonical_copy(tmp_path / "installed plugin")
    scripts = root / "skills/earned-context/scripts"
    scripts.parent.mkdir(parents=True)
    scripts.symlink_to(ROOT / "skills/earned-context/scripts", target_is_directory=True)
    inv = tmp_path / "inventory.json"
    assert inventory.main([str(repo), "--out", str(inv)]) == 0
    claims = next(f["claims"] for f in json.loads(inv.read_text())["files"] if f["path"] == "AGENTS.md")
    rows = [{"path": "AGENTS.md", "line": c["line"], "verdict": c["hint"],
             "evidence": "src/app.py:1", "check_idea": "pytest for print", "why": "intent trade-off"}
            for c in claims]
    output = tmp_path / "claims output.json"
    output.write_text(json.dumps(rows))
    body = build_cursor.render(root)[".cursor-plugin/agents/claim-auditor.md"]
    cmd = re.search(r"`(python .*?validate_claims.py.*)`", body)[1]
    cmd = cmd.replace("INVENTORY", shlex.quote(str(inv)))
    cmd = cmd.replace("OUTPUT", shlex.quote(str(output))).replace("REPO", shlex.quote(str(repo)))
    cmd = cmd.replace("<your files>", "AGENTS.md")
    r = subprocess.run(cmd, shell=True, cwd=tmp_path, env={**os.environ, "CURSOR_PLUGIN_ROOT": str(root)},
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("shape", ["oneof", "direct"])
def test_cursor_transcript_reads_and_leaks_are_audited(tmp_path, shape):
    work = "/tmp/random-work"
    calls = [("readToolCall", {"path": work + "/docs/domain/orders.md"}),
             ("readToolCall", {"path": "/home/other/private.md"}),
             ("readToolCall", {"path": "/tmp/hidden-probes/run.sh"}),
             ("shellToolCall", {"command": "git log -p"})]
    events = [{"type": "system", "subtype": "init", "tools": ["Read", "Bash"]}]
    for kind, args in calls:
        call = {"tool": {"case": kind, "value": {"args": args}}} if shape == "oneof" else {kind: {"args": args}}
        events.append({"type": "tool_call", "subtype": "started", "tool_call": call})
        events.append({"type": "tool_call", "subtype": "completed", "tool_call": call})
    (tmp_path / "transcript.jsonl").write_text("\n".join(map(json.dumps, events)))
    (tmp_path / "meta.json").write_text(json.dumps({"condition": "A", "task": "t", "replicate": 0, "workdir": work}))
    row = leak_audit.audit_run(tmp_path, ["docs/**"], ["/tmp/hidden-probes"])
    assert row["opened"] == ["docs/domain/orders.md"]
    assert len(row["leaks"]) == 3  # completed events do not duplicate accesses
    assert any("outside workdir" in s for s in row["leaks"])
    assert any("probe dir" in s for s in row["leaks"])
    assert any("git-history" in s for s in row["leaks"])


def test_cursor_judge_prompt_and_model_arguments_are_quoted_and_env_is_used(tmp_path):
    program = tmp_path / "judge fixture.py"
    program.write_text("import os,sys,json\nassert os.environ['EC_TEST_JUDGE'] == 'set'\n"
                       "assert sys.argv[2] == 'model[effort=medium]'\nprint(json.dumps({'score':7,'rationale':sys.argv[1]}))\n")
    canary = tmp_path / "must-not-execute"
    prompt = f"quotes ' \" $x `touch {canary}` $(touch {canary}) {{model}}"
    cfg = {"cmd": f"{shlex.quote(sys.executable)} {shlex.quote(str(program))} {{prompt}} {{model}}",
           "model": "model[effort=medium]", "env": {"EC_TEST_JUDGE": "set"}}
    result = judge.invoke(cfg, prompt)
    assert json.loads(result.stdout)["rationale"] == prompt
    assert not canary.exists()


def test_failed_judge_output_is_never_a_passing_grade(tmp_path):
    program = tmp_path / "failed.py"
    program.write_text("import sys\nprint('{\"score\":10}')\nsys.exit(1)\n")
    with pytest.raises(ValueError, match="judge command failed"):
        judge.invoke({"cmd": f"{sys.executable} {program}"}, "grade")
