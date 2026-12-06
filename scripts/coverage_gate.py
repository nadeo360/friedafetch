#!/usr/bin/env python3
"""Coverage gate: the total and the files that write, delete or check rights must not fall below their floor.

Reads coverage.json (pytest --cov --cov-report=json) and [tool.coverage_gate] from pyproject.toml. Lines and
branches count (--cov-branch). The floors sit a little below what the tests reach, so a change that adds code
without tests fails, and raising a floor is a deliberate step.
"""

from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(report: str = "coverage.json") -> int:
    gate = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["coverage_gate"]
    data = json.loads(Path(report).read_text(encoding="utf-8"))
    by_name = {Path(name).name: info["summary"]["percent_covered"] for name, info in data["files"].items()}
    problems = []
    total = data["totals"]["percent_covered"]
    print(f"total {total:.1f}% (floor {gate['total']}%)")
    if total < gate["total"]:
        problems.append(f"total {total:.1f}% < {gate['total']}%")
    for name, floor in sorted(gate.get("files", {}).items()):
        got = by_name.get(name)
        print(f"{name} {'missing' if got is None else f'{got:.1f}%'} (floor {floor}%)")
        if got is None or got < floor:
            problems.append(f"{name} {'missing' if got is None else f'{got:.1f}%'} < {floor}%")
    for problem in problems:
        print(f"::error::coverage: {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
