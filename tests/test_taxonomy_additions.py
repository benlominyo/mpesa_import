import uuid
from pathlib import Path

import pytest
from openpyxl import load_workbook

from finance_workflow.guarded_write import append_table_rows
from finance_workflow.taxonomy import Merchant, TaxonomyNode
from finance_workflow.taxonomy_additions import (
    TaxonomyAdditions,
    additions_round_trip_issues,
    merged_registries,
    validate_additions,
    write_additions,
)
from finance_workflow.workbook import read_snapshot
from tests.fixtures.workbooks import create_supported_workbook

TAX = ("Label ID", "Dimension", "Display Name", "Parent ID", "Active")


def nid(dim):
    return f"{dim}-{uuid.uuid4().hex}"


def _with_taxonomy(tmp_path: Path) -> Path:
    path = create_supported_workbook(tmp_path / "w.xlsx")
    book = load_workbook(path)
    append_table_rows(book, "Taxonomy", "TaxonomyTable", TAX, [
        dict(zip(TAX, ("food", "purpose", "Food", None, True))),
        dict(zip(TAX, ("groceries", "purpose", "Groceries", "food", True))),
        dict(zip(TAX, ("expense", "flow", "Expense", None, True))),
    ])
    append_table_rows(
        book, "Transaction Labels", "TransactionLabelsTable",
        ("Transaction ID", "Dimension", "Label ID", "Assignment Method", "Review Status"),
        [dict(zip(("Transaction ID", "Dimension", "Label ID", "Assignment Method", "Review Status"),
                  ("tx-jan-groceries", "purpose", "groceries", "manual", "pending")))],
    )
    book.save(path)
    return path


def _codes(tmp_path, nodes=(), merchants=()):
    snap = read_snapshot(_with_taxonomy(tmp_path))
    return [i.code for i in validate_additions(TaxonomyAdditions(tuple(nodes), tuple(merchants)), snap)]


def test_valid_purpose_path_and_flow_pass(tmp_path):
    snap = read_snapshot(_with_taxonomy(tmp_path))
    assert not [i for i in snap.issues if i.severity == "error"]
    a, b = nid("purpose"), nid("purpose")
    adds = TaxonomyAdditions(nodes=(TaxonomyNode(a, "purpose", "Transport", None, True),
                                    TaxonomyNode(b, "purpose", "Matatu", a, True),
                                    TaxonomyNode(nid("flow"), "flow", "Expense2", None, True)))
    assert validate_additions(adds, snap) == ()


@pytest.mark.parametrize("name", ["", "   ", "=HYPERLINK(\"x\")", "+254700", "-5", "@cmd", "a\tb", "x" * 121])
def test_invalid_names_rejected(tmp_path, name):
    assert _codes(tmp_path, [TaxonomyNode(nid("tag"), "tag", name, None, True)]) == ["invalid_name"]


def test_duplicate_name_case_and_space_insensitive(tmp_path):
    assert _codes(tmp_path, [TaxonomyNode(nid("purpose"), "purpose", " groceries ", "food", True)]) == ["duplicate_name"]


def test_duplicate_between_two_drafts(tmp_path):
    n = [TaxonomyNode(nid("purpose"), "purpose", "Fuel", None, True) for _ in range(2)]
    assert _codes(tmp_path, n) == ["duplicate_name"]


def test_parent_with_labels_rejected(tmp_path):
    assert _codes(tmp_path, [TaxonomyNode(nid("purpose"), "purpose", "Organic", "groceries", True)]) == ["parent_has_labels"]


def test_unknown_parent_and_flat_dimensions(tmp_path):
    a, b = nid("purpose"), nid("purpose")
    assert _codes(tmp_path, [TaxonomyNode(nid("purpose"), "purpose", "X", "nope", True)]) == ["unknown_parent"]
    cyc = [TaxonomyNode(a, "purpose", "A", b, True), TaxonomyNode(b, "purpose", "B", a, True)]
    assert _codes(tmp_path, cyc) == ["unknown_parent"] * 2
    assert _codes(tmp_path, [TaxonomyNode(nid("flow"), "flow", "Y", "food", True)]) == ["hierarchy_not_allowed"]


def test_bad_id_prefix_and_existing_id(tmp_path):
    assert _codes(tmp_path, [TaxonomyNode(nid("flow"), "purpose", "Z", None, True)]) == ["invalid_new_id"]
    assert _codes(tmp_path, [TaxonomyNode("food", "purpose", "Z", None, True)]) == ["invalid_new_id"]
    x = nid("tag")
    assert _codes(tmp_path, [TaxonomyNode(x, "tag", "T1", None, True), TaxonomyNode(x, "tag", "T2", None, True)]) == ["id_exists"]


def test_more_than_200_rejected(tmp_path):
    m = [Merchant(nid("merchant"), f"M{i}", True) for i in range(201)]
    assert _codes(tmp_path, merchants=m) == ["too_many_new_entries"]


def test_write_additions_round_trips(tmp_path):
    src = _with_taxonomy(tmp_path)
    snap = read_snapshot(src)
    p = nid("purpose")
    adds = TaxonomyAdditions(
        nodes=(TaxonomyNode(p, "purpose", " Transport ", None, True),),
        merchants=(Merchant(nid("merchant"), "Shell", True),),
    )
    book = load_workbook(src)
    write_additions(book, adds)
    out = tmp_path / "copy.xlsx"
    book.save(out)
    post = read_snapshot(out)
    assert not [i for i in post.issues if i.severity == "error"]
    assert additions_round_trip_issues(adds, post) == []
    assert additions_round_trip_issues(adds, snap)[0].code == "taxonomy_round_trip_failed"
    nodes, merchants = merged_registries(snap, adds)
    assert p in {n.label_id for n in nodes} and "Shell" in {m.display_name for m in merchants}
