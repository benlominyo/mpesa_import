"""Serve the local API on a synthetic workbook for Playwright.

Usage: serve_synthetic_api.py [TMPDIR] [--port PORT] [--fixture NAME]
Without TMPDIR a fresh temporary directory is used. The workbook is always
TMPDIR/workbooks/synthetic.xlsx and the bind host is always 127.0.0.1. Only generated
fixtures are written; never point this at real finance data.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))

from write_workbook import FIXTURES, REPO, write_workbook  # noqa: E402

sys.path.insert(0, str(REPO))


def main(argv: list[str]) -> None:
    import uvicorn

    from finance_workflow.api.app import create_app

    parser = argparse.ArgumentParser()
    parser.add_argument("tmpdir", nargs="?", type=Path)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--fixture", choices=sorted(FIXTURES), default="supported")
    args = parser.parse_args(argv)
    tmpdir = args.tmpdir or Path(tempfile.mkdtemp(prefix="finance-e2e-"))
    tmpdir.mkdir(parents=True, exist_ok=True)
    index = tmpdir / "index.sqlite3"
    index.unlink(missing_ok=True)
    workbook = write_workbook(tmpdir, args.fixture)
    app = create_app(workbook, index)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main(sys.argv[1:])
