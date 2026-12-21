"""Synthetic statement fixtures for parser tests."""

from __future__ import annotations

from pathlib import Path


def write_synthetic_pdf(path: Path) -> Path:
    """Write an empty .pdf placeholder; parser tests replace pdfplumber.open."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4\n% synthetic parser fixture\n")
    return path


_COLUMN_EDGES = [50, 150, 300, 450, 530, 580, 630, 700]
_ROW_HEIGHT = 20
_TABLE_TOP = 700


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _ruled_table_ops(rows: list[list[str]]) -> str:
    ops = ["0 0 0 RG 0.8 w"]
    ys = [_TABLE_TOP - index * _ROW_HEIGHT for index in range(len(rows) + 1)]
    for y in ys:
        ops.append(f"{_COLUMN_EDGES[0]} {y} m {_COLUMN_EDGES[-1]} {y} l S")
    for x in _COLUMN_EDGES:
        ops.append(f"{x} {ys[0]} m {x} {ys[-1]} l S")
    for row_index, row in enumerate(rows):
        assert len(row) <= len(_COLUMN_EDGES) - 1, "synthetic row wider than the ruled columns"
        for column_index, text in enumerate(row):
            if text:
                x = _COLUMN_EDGES[column_index] + 3
                y = ys[row_index] - 13
                ops.append(f"BT /F1 8 Tf {x} {y} Td ({_escape_pdf_text(text)}) Tj ET")
    return "\n".join(ops)


def _pdf_stream(content: str) -> bytes:
    data = content.encode("latin-1")
    return f"<< /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream"


def write_ruled_statement_pdf(path: Path, pages: list[list[list[str]]]) -> Path:
    """Write a minimal PDF with one ruled table per page, for real pdfplumber extraction.

    Each page is one table: a list of rows, each row a list of at most seven cell strings.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    page_count = len(pages)
    objects: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: f"<< /Type /Pages /Kids [{' '.join(f'{3 + i * 2} 0 R' for i in range(page_count))}] /Count {page_count} >>".encode(),
    }
    font_number = 3 + page_count * 2
    for index, rows in enumerate(pages):
        page_number = 3 + index * 2
        content_number = page_number + 1
        objects[page_number] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content_number} 0 R "
            f"/Resources << /Font << /F1 {font_number} 0 R >> >> >>"
        ).encode()
        objects[content_number] = _pdf_stream(_ruled_table_ops(rows))
    objects[font_number] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"

    out = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += f"{number} 0 obj\n".encode() + objects[number] + b"\nendobj\n"
    xref_offset = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for number in sorted(objects):
        out += f"{offsets[number]:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))
    return path
