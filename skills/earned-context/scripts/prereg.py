#!/usr/bin/env python3
"""Pre-registration: validate and hash-lock the experiment plan before any run.

usage:
  prereg.py lock prereg.json     # validates, writes prereg.json.lock (sha256)
  prereg.py verify prereg.json   # exit 1 if the plan changed since lock
"""
from __future__ import annotations

import sys
from pathlib import Path

from common import PreregError, load_prereg, sha256_file


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 2 or argv[0] not in {"lock", "verify"}:
        print(__doc__, file=sys.stderr)
        return 2
    cmd, path = argv[0], Path(argv[1])
    lock = path.with_suffix(path.suffix + ".lock")
    try:
        if cmd == "lock":
            if lock.exists() and lock.read_text().strip() != sha256_file(path):
                raise PreregError("already locked with a different plan; edits after lock are not allowed. "
                                  "Delete runs/ and the lock only if no replicate has started.")
            load_prereg(path, require_lock=False)
            lock.write_text(sha256_file(path) + "\n")
            print(f"locked {path} sha256={sha256_file(path)}")
        else:
            load_prereg(path)
            print("prereg OK")
    except PreregError as e:
        print(f"PREREG ERROR: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
