#!/usr/bin/env python3
"""Build one history-free snapshot per condition from a single base commit.

Each snapshot = `git archive BASE` minus the text-under-test files that the
condition does not keep. Snapshots have no git history, so a run cannot
`git log`/`git show` its way to text that was removed.

A condition may set "base": REF (e.g. A0 = the pre-prune commit, to test
whether pruning cost anything); its code may then differ only if it sets
"code_may_differ": true, and the differing files are listed in the manifest.

Verifies the other conditions differ ONLY in text-under-test paths and that byte
size strictly increases along prereg `order`.

usage: conditions.py PREREG REPO BASE_REF OUT_DIR
"""
from __future__ import annotations

import hashlib
import io
import subprocess
import sys
import tarfile
from pathlib import Path

from common import PreregError, dump, load_prereg, matches


def snapshot(repo: Path, ref: str) -> dict[str, bytes]:
    raw = subprocess.run(["git", "archive", "--format=tar", ref], cwd=repo, capture_output=True, check=True).stdout
    files = {}
    with tarfile.open(fileobj=io.BytesIO(raw)) as tf:
        for m in tf.getmembers():
            if m.isfile():
                files[m.name] = tf.extractfile(m).read()
    return files


def select(files: dict[str, bytes], tut: list[str], keep: list[str]) -> dict[str, bytes]:
    return {p: b for p, b in files.items() if not matches(p, tut) or matches(p, keep)}


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 4:
        print(__doc__, file=sys.stderr)
        return 2
    prereg_path, repo, ref, out = Path(argv[0]), Path(argv[1]), argv[2], Path(argv[3])
    try:
        pr = load_prereg(prereg_path)
    except PreregError as e:
        print(f"PREREG ERROR: {e}", file=sys.stderr)
        return 1
    base = snapshot(repo, ref)
    tut = pr["text_under_test"]
    built, manifest = {}, {"base_ref": ref, "conditions": {}}
    for cond in pr["order"]:
        spec = pr["conditions"][cond]
        # A condition may pin its own base (e.g. A0 = the pre-prune commit). Its code may differ
        # from BASE (step 2 added checks), so it must opt in with code_may_differ.
        files = select(snapshot(repo, spec["base"]) if spec.get("base") else base, tut, spec["keep"])
        built[cond] = files
        dest = out / cond
        for p, b in files.items():
            (dest / p).parent.mkdir(parents=True, exist_ok=True)
            (dest / p).write_bytes(b)
        text = {p: len(b) for p, b in files.items() if matches(p, tut)}
        manifest["conditions"][cond] = {
            "base": spec.get("base", ref),
            "text_files": sorted(text), "text_bytes": sum(text.values()),
            "tree_sha256": hashlib.sha256(b"".join(p.encode() + b"\0" + files[p] for p in sorted(files))).hexdigest()}

    # Invariant 1: non-text files identical across all conditions.
    errors = []
    ref_cond = next((c for c in pr["order"] if not pr["conditions"][c].get("base")), None)
    if ref_cond is None:
        errors.append("at least one condition must use BASE (no 'base' override)")
    for cond in pr["order"]:
        if cond == ref_cond or ref_cond is None:
            continue
        diff = {p for p in set(built[cond]) ^ set(built[ref_cond]) if not matches(p, tut)}
        diff |= {p for p in set(built[cond]) & set(built[ref_cond])
                 if not matches(p, tut) and built[cond][p] != built[ref_cond][p]}
        spec = pr["conditions"][cond]
        if spec.get("base"):
            manifest["conditions"][cond]["code_diff_vs_base"] = sorted(diff)
            if diff and not spec.get("code_may_differ"):
                errors.append(f"{cond} pins base {spec['base']} and its code differs from BASE "
                              f"({sorted(diff)[:5]}); set code_may_differ: true to accept")
        elif diff:
            errors.append(f"{cond} vs {ref_cond} differ outside text_under_test: {sorted(diff)[:5]}")
    # Invariant 2: strictly increasing text along order.
    sizes = [manifest["conditions"][c]["text_bytes"] for c in pr["order"]]
    if sizes != sorted(sizes) or len(set(sizes)) != len(sizes):
        errors.append(f"text bytes must strictly increase along order {pr['order']}: {sizes}")
    dump(manifest, out / "manifest.json")
    if errors:
        print("\n".join("CONDITION ERROR: " + e for e in errors), file=sys.stderr)
        return 1
    for c in pr["order"]:
        m = manifest["conditions"][c]
        print(f"{c}: {len(m['text_files'])} text files, {m['text_bytes']} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
