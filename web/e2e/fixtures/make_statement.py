"""Write a ruled synthetic M-Pesa statement PDF for the import e2e test.

Usage: make_statement.py OUT.pdf. Row E2E1 repeats the workbook's
"Synthetic groceries" row, so it is a duplicate candidate. E2E2 matches the
"synthetic market" alias, so it gets a rule suggestion. E2E3 has no evidence.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from tests.fixtures.statements import write_ruled_statement_pdf  # noqa: E402

HEADER = ["Receipt No.", "Completion Time", "Details", "Transaction Status", "Paid In", "Withdrawn", "Balance"]
ROWS = [
    ["E2E1", "2026-01-06 10:30:00", "Synthetic groceries", "Completed", "", "125.00", "875.00"],
    ["E2E2", "2026-01-20 09:00:00", "Synthetic market stall", "Completed", "", "40.00", "835.00"],
    ["E2E3", "2026-01-21 09:00:00", "Synthetic bus fare", "Completed", "", "15.50", "819.50"],
]

if __name__ == "__main__":
    write_ruled_statement_pdf(Path(sys.argv[1]), [[HEADER, *ROWS]])
