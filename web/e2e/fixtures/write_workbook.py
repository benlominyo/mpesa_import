"""Write a synthetic fixture workbook to DIR/workbooks/synthetic.xlsx.

The extra folder keeps the import log (written to <workbook>/../../local-data)
inside DIR.

Usage: write_workbook.py DIR NAME. Playwright specs call this to swap the
workbook the running e2e API reads, then refresh the index.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from tests.fixtures.workbooks import create_period_alias_workbook, create_supported_workbook  # noqa: E402



def create_import_review_workbook(path: Path) -> Path:
    """The supported workbook plus a small Purpose tree and one merchant alias."""
    from openpyxl import load_workbook

    create_supported_workbook(path)
    book = load_workbook(path)
    taxonomy = book["Taxonomy"]
    for row in (
        ["purpose_household", "purpose", "Household", None, True],
        ["purpose_groceries", "purpose", "Groceries", "purpose_household", True],
        ["purpose_transport", "purpose", "Transport", "purpose_household", True],
    ):
        taxonomy.append(row)
    taxonomy.tables["TaxonomyTable"].ref = "A1:E4"
    book["Merchants"].append(["merchant_market", "Synthetic Market", True])
    book["Merchants"].tables["MerchantsTable"].ref = "A1:C2"
    book["Merchant Aliases"].append(["alias_market", "merchant_market", "synthetic market", "prefix", True])
    book["Merchant Aliases"].tables["MerchantAliasesTable"].ref = "A1:E2"
    book.save(path)
    book.close()
    return path


def create_organize_workbook(path: Path) -> Path:
    """The supported workbook (3 description groups, IDs on every row, no labels) plus Food > Groceries and an unused Flow."""
    from openpyxl import load_workbook

    create_supported_workbook(path)
    book = load_workbook(path)
    taxonomy = book["Taxonomy"]
    for row in (
        ["purpose_food", "purpose", "Food", None, True],
        ["purpose_groceries", "purpose", "Groceries", "purpose_food", True],
        ["flow_typo", "flow", "Expnse", None, True],
    ):
        taxonomy.append(row)
    taxonomy.tables["TaxonomyTable"].ref = "A1:E4"
    book.save(path)
    book.close()
    return path


FIXTURES = {
    "supported": create_supported_workbook,
    "period_alias": create_period_alias_workbook,
    "import_review": create_import_review_workbook,
    "organize": create_organize_workbook,
}


def write_workbook(directory: Path, name: str) -> Path:
    folder = directory / "workbooks"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "synthetic.xlsx"
    tmp = folder / "synthetic.tmp.xlsx"
    FIXTURES[name](tmp)
    tmp.replace(path)  # atomic, so the API never reads a half-written file
    return path


if __name__ == "__main__":
    write_workbook(Path(sys.argv[1]), sys.argv[2])
