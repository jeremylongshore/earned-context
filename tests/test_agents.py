"""Agent config is tested code: frontmatter must match evals/agents/settings.json."""
import json
import re
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
SETTINGS = json.loads((ROOT / "evals/agents/settings.json").read_text())
AGENTS = sorted((ROOT / "agents").glob("*.md"))


def test_plugin_listing_has_supported_icon_and_description():
    raw = (ROOT / '.claude-plugin/icon.png').read_bytes()
    assert raw[:8] == b'\x89PNG\r\n\x1a\n'
    width, height = struct.unpack('>II', raw[16:24])
    assert width == height and 512 <= width <= 2048
    assert len(raw) < 2_000_000
    catalog = json.loads((ROOT / '.claude-plugin/marketplace.json').read_text())
    assert catalog['metadata']['description'].strip()


def frontmatter(p):
    m = re.match(r"---\n(.*?)\n---\n", p.read_text(), re.S)
    assert m, f"{p} has no frontmatter"
    return dict(line.split(":", 1) for line in m.group(1).splitlines() if ":" in line)


def test_every_agent_has_settings():
    assert {p.stem for p in AGENTS} == {k for k in SETTINGS if not k.startswith("_")}


@pytest.mark.parametrize("path", AGENTS, ids=lambda p: p.stem)
def test_frontmatter_matches_settings(path):
    fm = {k.strip(): v.strip() for k, v in frontmatter(path).items()}
    s = SETTINGS[path.stem]
    assert fm["name"] == path.stem
    assert (fm["model"], fm["effort"]) == (s["model"], s["effort"]), \
        f"{path.name} says {fm['model']}/{fm['effort']} but settings.json says {s['model']}/{s['effort']} — rerun tune_agents.py"


@pytest.mark.parametrize("path", AGENTS, ids=lambda p: p.stem)
def test_agent_references_existing_scripts(path):
    scripts = ROOT / "skills/earned-context/scripts"
    for name in re.findall(r"scripts/(\w+\.py)", path.read_text()):
        assert (scripts / name).exists(), f"{path.name} references missing {name}"


def test_seed_cases_are_well_formed():
    for case in (ROOT / "evals/agents").glob("*/cases/*/case.json"):
        spec = json.loads(case.read_text())
        assert {"prompt", "gate"} <= spec.keys()
