"""Serve the local API on a synthetic workbook for Playwright.

Usage: serve_synthetic_api.py [TMPDIR] [--port PORT]. Without TMPDIR a fresh
temporary directory is used. The bind host is always 127.0.0.1. Only generated fixtures are written; never point this at
real finance data.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from finance_workflow.api.app import create_app  # noqa: E402
from tests.fixtures.workbooks import create_supported_workbook  # noqa: E402


def main(argv: list[str]) -> None:
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("tmpdir", nargs="?", type=Path)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    tmpdir = args.tmpdir or Path(tempfile.mkdtemp(prefix="finance-e2e-"))
    tmpdir.mkdir(parents=True, exist_ok=True)
    workbook = create_supported_workbook(tmpdir / "synthetic.xlsx")
    app = create_app(workbook, tmpdir / "index.sqlite3")
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main(sys.argv[1:])
