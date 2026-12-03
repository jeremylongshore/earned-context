import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "earned-context" / "scripts"
sys.path.insert(0, str(SCRIPTS))


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin"})


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    files = {
        "src/app.py": "def parse_order(x):\n    return x\n",
        "AGENTS.md": "# Agents\n\n- Never use `print(` in library code.\n- `parse_order` returns its input.\n"
                     "- Prefer clarity over cleverness when the trade-off is unclear.\n",
        "CLAUDE.md": "Keep changes small.\n",
        "docs/domain/orders.md": "Orders are immutable after checkout; this matters because refunds replay them.\n",
        "docs/arch.md": "The app lives in `src/app.py` and `src/missing.py`.\n",
        "skills/foo/SKILL.md": "---\nname: foo\n---\nAlways run `ruff` before committing.\n",
    }
    for p, c in files.items():
        (r / p).parent.mkdir(parents=True, exist_ok=True)
        (r / p).write_text(c)
    git(r, "init", "-q", "-b", "main")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "base")
    return r
