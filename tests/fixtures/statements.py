"""Synthetic statement fixtures for parser tests."""

from __future__ import annotations

from pathlib import Path


def write_synthetic_pdf(path: Path) -> Path:
    """Write an empty .pdf placeholder; parser tests replace pdfplumber.open."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4\n% synthetic parser fixture\n")
    return path
