#!/usr/bin/env python3
"""Print integrity.json for an integration folder: its version and the SHA-256 of every file (release workflow)."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

LIST_NAME = "integrity.json"


def listing(folder: Path) -> dict:
    files = {
        path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*"))
        if path.is_file() and path.name != LIST_NAME and "__pycache__" not in path.parts and path.suffix != ".pyc"
    }
    version = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["version"]
    return {"version": version, "files": files}


if __name__ == "__main__":
    print(json.dumps(listing(Path(sys.argv[1] if len(sys.argv) > 1 else ".")), indent=1, sort_keys=True))
