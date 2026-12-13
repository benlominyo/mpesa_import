#!/usr/bin/env python3
"""Create the blank, private finance workbook template."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
DEFAULT_OUTPUT = REPO_ROOT / "data" / "workbooks" / "finance.xlsx"
BACKUP_DIR = REPO_ROOT / "data" / "workbooks" / "backups"


def _validate_output(path: Path) -> Path:
    path = path.expanduser()
    if path.suffix.lower() != ".xlsx":
        raise ValueError("output must be an .xlsx workbook, not a statement or other file")
    if path.is_dir():
        raise IsADirectoryError(f"output is a directory: {path}")
    if path.is_symlink():
        raise ValueError("output must not be a symbolic link")
    if not path.parent.is_dir():
        raise FileNotFoundError(f"output directory does not exist: {path.parent}")
    return path


def _backup_existing(path: Path) -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup_path = BACKUP_DIR / f"{path.stem}-{timestamp}.xlsx"
    suffix = 1
    while backup_path.exists():
        backup_path = BACKUP_DIR / f"{path.stem}-{timestamp}-{suffix}.xlsx"
        suffix += 1

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.stem}-backup-",
        suffix=".tmp",
        dir=BACKUP_DIR,
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    try:
        shutil.copy2(path, temporary_path)
        os.replace(temporary_path, backup_path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return backup_path


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f".xlsx destination (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="back up and interactively confirm replacement of an existing workbook",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        output = _validate_output(args.output)
        exists = output.exists()
        if exists and not args.replace:
            raise FileExistsError(f"output already exists; use --replace to back it up and confirm replacement: {output}")

        backup_path = None
        if exists:
            if not sys.stdin.isatty():
                raise RuntimeError("replacement requires an interactive terminal confirmation")
            confirmation = input(f"A backup will be saved before replacing {output}. Type REPLACE to continue: ")
            if confirmation != "REPLACE":
                print("Replacement cancelled; the existing workbook was left unchanged.", file=sys.stderr)
                return 1
            backup_path = _backup_existing(output)

        # Imported after CLI validation so an invalid destination never loads or writes a workbook.
        from finance_workflow.template import create_finance_template

        create_finance_template(output, replace_existing=exists)
    except (FileExistsError, FileNotFoundError, IsADirectoryError, OSError, RuntimeError, ValueError) as exc:
        print(f"Template output error: {exc}", file=sys.stderr)
        return 2

    print(f"Created blank finance template: {output}")
    if backup_path is not None:
        print(f"Previous workbook backed up to: {backup_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
