from pathlib import Path

import pytest
from openpyxl import load_workbook

from finance_workflow.guarded_write import append_table_rows
from finance_workflow.label_groups import build_label_groups
from finance_workflow.saved_terms import SavedTerm, delete_saved_term, list_saved_terms
from finance_workflow.workbook import read_snapshot, workbook_fingerprint
from tests.fixtures.workbooks import create_supported_workbook

TAX = ("Label ID", "Dimension", "Display Name", "Parent ID", "Active")
MER = ("Merchant ID", "Display Name", "Active")
ALI = ("Alias ID", "Merchant ID", "Normalized Pattern", "Match Type", "Active")
LAB = ("Transaction ID", "Dimension", "Label ID", "Assignment Method", "Review Status")


def _workbook(tmp_path: Path, name: str = "w.xlsx") -> Path:
    path = create_supported_workbook(tmp_path / name)
    book = load_workbook(path)
    for sheet, table, headers, rows in (
        ("Taxonomy", "TaxonomyTable", TAX, (
            ("food", "purpose", "Food", None, True),
            ("groceries", "purpose", "Groceries", "food", True),
            ("rent", "purpose", "Rent", None, True),
            ("expense", "flow", "Expense", None, True),
            ("flow_tar", "flow", "tar", None, True),
            ("weekly", "tag", "Weekly", None, True),
        )),
        ("Merchants", "MerchantsTable", MER, (("shop", "Shop", True), ("safa", "safa", True))),
        ("Merchant Aliases", "MerchantAliasesTable", ALI, (
            ("a1", "shop", "synthetic groceries", "exact", True),
            ("a2", "shop", "synthetic grocer", "prefix", False),
            ("a3", "safa", "synthetic nothing", "exact", True),
        )),
        ("Transaction Labels", "TransactionLabelsTable", LAB, (
            ("tx-jan-groceries", "purpose", "groceries", "manual", "owner-approved"),
            ("tx-jan-groceries", "flow", "expense", "manual", "owner-approved"),
            ("tx-jan-groceries", "tag", "weekly", "manual", "owner-approved"),
            ("tx-feb-rent", "purpose", "rent", "manual", "owner-approved"),
            ("tx-feb-rent", "flow", "expense", "manual", "owner-approved"),
        )),
    ):
        append_table_rows(book, sheet, table, headers, [dict(zip(headers, row)) for row in rows])
    book.save(path)
    return path


def _delete(path: Path, dimension: str, term_id: str, **kwargs):
    fingerprint = kwargs.pop("fingerprint", None) or workbook_fingerprint(path)
    return delete_saved_term(path, fingerprint, dimension, term_id, **{"confirmed": True, **kwargs})


def _labels(path: Path) -> set[tuple[str, str, str]]:
    return {(l.transaction_id, l.dimension, l.label_id) for l in read_snapshot(path).transaction_labels}


def _codes(result):
    return [issue.code for issue in result.issues]


def test_list_shows_paths_counts_and_children(tmp_path):
    terms = list_saved_terms(read_snapshot(_workbook(tmp_path)))
    assert [t for t in terms if t.dimension == "purpose"] == [
        SavedTerm("food", "purpose", "Food", True, 0, True),
        SavedTerm("groceries", "purpose", "Food › Groceries", True, 1, False),
        SavedTerm("rent", "purpose", "Rent", True, 1, False),
    ]
    assert {(t.dimension, t.name, t.row_count) for t in terms if t.dimension != "purpose"} == {
        ("flow", "Expense", 2), ("flow", "tar", 0), ("tag", "Weekly", 1),
        ("merchant", "Shop", 1), ("merchant", "safa", 0),
    }


def test_a_merchant_row_matching_two_merchants_counts_for_neither(tmp_path):
    path = _workbook(tmp_path)
    book = load_workbook(path)
    append_table_rows(book, "Merchant Aliases", "MerchantAliasesTable", ALI,
                      [dict(zip(ALI, ("a4", "safa", "synthetic gro", "prefix", True)))])
    book.save(path)
    counts = {t.name: t.row_count for t in list_saved_terms(read_snapshot(path)) if t.dimension == "merchant"}
    assert counts == {"Shop": 0, "safa": 0}


def test_delete_unused_flow_changes_nothing_else(tmp_path):
    path = _workbook(tmp_path)
    before = read_snapshot(path)

    result = _delete(path, "flow", "flow_tar")

    assert result.success, result.issues
    assert Path(result.backup_path).exists()
    after = read_snapshot(path)
    assert [n for n in before.taxonomy_nodes if n.label_id != "flow_tar"] == list(after.taxonomy_nodes)
    assert after.transactions == before.transactions
    assert after.transaction_labels == before.transaction_labels
    assert (after.merchants, after.merchant_aliases) == (before.merchants, before.merchant_aliases)
    assert load_workbook(path)["Taxonomy"].tables["TaxonomyTable"].ref == "A1:E6"


@pytest.mark.parametrize("dimension,term_id", [("flow", "expense"), ("tag", "weekly")])
def test_delete_used_flow_or_tag_clears_only_that_value(tmp_path, dimension, term_id):
    path = _workbook(tmp_path)
    before = _labels(path)
    assert _delete(path, dimension, term_id).success
    assert _labels(path) == {label for label in before if label[1:] != (dimension, term_id)}


def test_delete_used_purpose_sends_its_rows_back_to_needs_labels(tmp_path):
    path = _workbook(tmp_path)
    assert _delete(path, "purpose", "groceries").success
    snap = read_snapshot(path)
    assert ("tx-jan-groceries", "flow", "expense") in _labels(path)
    status = {g.transaction_ids: g.status for g in build_label_groups(snap, include_suggestions=False)[0]}
    assert status[("tx-jan-groceries",)] == "unlabeled"
    assert status[("tx-feb-rent",)] == "labeled"


def test_delete_merchant_removes_its_rules(tmp_path):
    path = _workbook(tmp_path)
    assert _delete(path, "merchant", "shop").success
    snap = read_snapshot(path)
    assert [m.merchant_id for m in snap.merchants] == ["safa"]
    assert [a.alias_id for a in snap.merchant_aliases] == ["a3"]


def test_deleting_every_merchant_leaves_a_working_empty_table(tmp_path):
    path = _workbook(tmp_path)
    assert _delete(path, "merchant", "shop").success
    assert _delete(path, "merchant", "safa").success
    book = load_workbook(path)
    # Excel calls a table without a data row corrupt, so one blank row stays; the next term fills it.
    assert book["Merchants"].tables["MerchantsTable"].ref == "A1:C2"
    assert book["Merchant Aliases"].tables["MerchantAliasesTable"].ref == "A1:E2"
    append_table_rows(book, "Merchants", "MerchantsTable", MER, [dict(zip(MER, ("new", "New", True)))])
    book.save(path)
    assert load_workbook(path)["Merchants"].tables["MerchantsTable"].ref == "A1:C2"
    assert [m.merchant_id for m in read_snapshot(path).merchants] == ["new"]
    assert _delete(path, "merchant", "new").success
    assert load_workbook(path)["Merchants"].tables["MerchantsTable"].ref == "A1:C2"


def test_only_the_named_kind_and_id_go(tmp_path):
    path = _workbook(tmp_path)
    book = load_workbook(path)
    # The same ID as a Merchant and as a Tag, and a second Merchant with the same name.
    append_table_rows(book, "Taxonomy", "TaxonomyTable", TAX, [dict(zip(TAX, ("safa", "tag", "safa", None, True)))])
    append_table_rows(book, "Merchants", "MerchantsTable", MER, [dict(zip(MER, ("safa2", "safa", True)))])
    book.save(path)
    assert _delete(path, "merchant", "safa").success
    snap = read_snapshot(path)
    assert "safa" in {n.label_id for n in snap.taxonomy_nodes}
    assert {m.merchant_id for m in snap.merchants} == {"shop", "safa2"}


def test_one_id_used_by_two_kinds_loses_only_the_chosen_kind(tmp_path):
    path = _workbook(tmp_path)
    book = load_workbook(path)
    append_table_rows(book, "Taxonomy", "TaxonomyTable", TAX,
                      [dict(zip(TAX, ("flow_tar", "tag", "Holiday", None, True)))])
    book.save(path)
    names = {(t.dimension, t.name) for t in list_saved_terms(read_snapshot(path)) if t.term_id == "flow_tar"}
    assert names == {("flow", "tar"), ("tag", "Holiday")}
    assert _delete(path, "flow", "flow_tar").success
    assert [(n.dimension, n.display_name) for n in read_snapshot(path).taxonomy_nodes if n.label_id == "flow_tar"] == [
        ("tag", "Holiday")]


def test_parent_goes_only_after_its_children_even_inactive_ones(tmp_path):
    path = _workbook(tmp_path)
    book = load_workbook(path)
    book["Taxonomy"]["E3"] = False  # retire Groceries
    book["Transaction Labels"]["C2"] = "rent"
    book.save(path)
    terms = {t.term_id: t for t in list_saved_terms(read_snapshot(path))}
    assert terms["food"].has_children and terms["groceries"].active is False
    before = path.read_bytes()
    assert _codes(_delete(path, "purpose", "food")) == ["term_has_children"]
    assert path.read_bytes() == before
    assert _delete(path, "purpose", "groceries").success
    assert _delete(path, "purpose", "food").success


def test_refusals_write_nothing(tmp_path):
    path = _workbook(tmp_path)
    before = path.read_bytes()
    assert _codes(_delete(path, "flow", "flow_tar", confirmed=False)) == ["confirmation_required"]
    assert _codes(_delete(path, "flow", "flow_tar", fingerprint="0" * 64)) == ["stale_change"]
    assert _codes(_delete(path, "flow", "missing")) == ["term_not_found"]
    assert _codes(_delete(path, "tag", "flow_tar")) == ["term_not_found"]
    lock = path.with_name(f"~${path.name}")
    lock.write_text("")
    assert _codes(_delete(path, "flow", "flow_tar")) == ["workbook_locked"]
    lock.unlink()
    assert path.read_bytes() == before


def test_audit_log_holds_no_term_name(tmp_path):
    folder = tmp_path / "data" / "workbooks"
    folder.mkdir(parents=True)
    path = _workbook(folder)
    assert _delete(path, "merchant", "safa").success
    log = (tmp_path / "data" / "local-data" / "import-log.jsonl").read_text()
    assert '"operation": "delete_term"' in log and '"dimension": "merchant"' in log
    assert "safa" not in log
