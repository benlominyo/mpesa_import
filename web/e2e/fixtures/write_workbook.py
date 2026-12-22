"""Write a synthetic fixture workbook to DIR/synthetic.xlsx.

Usage: write_workbook.py DIR NAME. Playwright specs call this to swap the
workbook the running e2e API reads, then refresh the index.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from tests.fixtures.workbooks import create_period_alias_workbook, create_supported_workbook  # noqa: E402

FIXTURES = {"supported": create_supported_workbook, "period_alias": create_period_alias_workbook}


def write_workbook(directory: Path, name: str) -> Path:
    path = directory / "synthetic.xlsx"
    tmp = directory / "synthetic.tmp.xlsx"
    FIXTURES[name](tmp)
    tmp.replace(path)  # atomic, so the API never reads a half-written file
    return path


if __name__ == "__main__":
    write_workbook(Path(sys.argv[1]), sys.argv[2])
