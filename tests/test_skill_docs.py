"""Exercise the installed skill's entry points without credentials or model calls."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import pytest
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/earned-context"


def test_skill_reference_navigation_resolves():
    """A dispatched skill must reach its scripts/templates and on-demand guide."""
    for doc in [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]:
        for destination in re.findall(r"\[[^\]]+\]\(([^)]+)\)", doc.read_text()):
            url = urlsplit(destination)
            if not url.scheme and url.path:
                target = (doc.parent / unquote(url.path)).resolve()
                assert target.is_relative_to(ROOT), (doc, destination)
                assert target.is_file(), (doc, destination)


@pytest.mark.parametrize("root_env", ["CLAUDE_PLUGIN_ROOT", "CURSOR_PLUGIN_ROOT"])
def test_published_inventory_example_is_portable_and_read_only(repo, tmp_path, root_env):
    """Run the actual documented command away from the plugin, with spaced paths."""
    plugin = tmp_path / "installed plugin"
    plugin.symlink_to(ROOT, target_is_directory=True)
    output = tmp_path / "scratch output"
    output.mkdir()
    doc = (SKILL / "references/experiment.md").read_text()
    command = re.search(r"```bash\n(.*?)\n```", doc, re.S).group(1)
    before = subprocess.check_output(["git", "status", "--porcelain=v1"], cwd=repo)
    python_bin = tmp_path / "bin"
    python_bin.mkdir()
    (python_bin / "python").symlink_to(sys.executable)
    env = {k: v for k, v in os.environ.items() if k not in {"CLAUDE_PLUGIN_ROOT", "CURSOR_PLUGIN_ROOT"}}
    env.update({root_env: str(plugin), "EC_REPO": str(repo),
           "EC_OUT": str(output), "PATH": f"{python_bin}{os.pathsep}{os.environ['PATH']}"}
    )
    result = subprocess.run(["bash", "-c", command], cwd=output, env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    inventory = json.loads((output / "inventory.json").read_text())
    files = {row["path"] for row in inventory["files"]}
    assert {"AGENTS.md", "CLAUDE.md", "docs/domain/orders.md"} <= files
    assert "src/app.py" not in files
    assert (output / "inventory.md").read_text().startswith("| file | bytes |")
    assert subprocess.check_output(["git", "status", "--porcelain=v1"], cwd=repo) == before
