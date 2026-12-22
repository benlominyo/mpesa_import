import uuid
from pathlib import Path

from openpyxl import load_workbook

from finance_workflow.excel import validate_excel_classification
from finance_workflow.guarded_write import append_table_rows
from finance_workflow.label_changes import (
    LabelChange,
    LabelChangeSet,
    apply_label_changes,
    check_label_changes,
)
from finance_workflow.taxonomy import Merchant, TaxonomyNode, TransactionLabel, taxonomy_fingerprint
from finance_workflow.taxonomy_additions import TaxonomyAdditions
from finance_workflow.workbook import read_snapshot, workbook_fingerprint
from tests.fixtures.workbooks import create_supported_workbook

TAX = ("Label ID", "Dimension", "Display Name", "Parent ID", "Active")
MER = ("Merchant ID", "Display Name", "Active")
ALI = ("Alias ID", "Merchant ID", "Normalized Pattern", "Match Type", "Active")
LAB = ("Transaction ID", "Dimension", "Label ID", "Assignment Method", "Review Status")


def _workbook(tmp_path: Path, aliases=()) -> Path:
    path = create_supported_workbook(tmp_path / "w.xlsx")
    book = load_workbook(path)
    append_table_rows(book, "Taxonomy", "TaxonomyTable", TAX, [dict(zip(TAX, row)) for row in (
        ("food", "purpose", "Food", None, True),
        ("groceries", "purpose", "Groceries", "food", True),
        ("dining", "purpose", "Dining", "food", True),
        ("salary", "purpose", "Salary", None, True),
        ("expense", "flow", "Expense", None, True),
        ("income", "flow", "Income", None, True),
        ("t1", "tag", "T1", None, True),
        ("t2", "tag", "T2", None, True),
    )])
    append_table_rows(book, "Merchants", "MerchantsTable", MER, [dict(zip(MER, row)) for row in (
        ("m1", "M1", True),
        ("m2", "M2", True),
    )])
    append_table_rows(book, "Merchant Aliases", "MerchantAliasesTable", ALI,
                      [dict(zip(ALI, row)) for row in aliases])
    append_table_rows(book, "Transaction Labels", "TransactionLabelsTable", LAB, [dict(zip(LAB, row)) for row in (
        ("tx-jan-salary", "purpose", "salary", "manual", "owner-approved"),
        ("tx-jan-groceries", "purpose", "groceries", "manual", "owner-approved"),
        ("tx-jan-groceries", "flow", "expense", "manual", "owner-approved"),
        ("tx-jan-groceries", "tag", "t1", "manual", "owner-approved"),
        ("tx-jan-groceries", "tag", "t2", "manual", "owner-approved"),
        ("tx-feb-rent", "purpose", "dining", "manual", "owner-approved"),
    )])
    book.save(path)
    return path


def _set(path: Path, changes, additions=TaxonomyAdditions()) -> LabelChangeSet:
    snap = read_snapshot(path)
    return LabelChangeSet(
        source_fingerprint=workbook_fingerprint(path),
        taxonomy_fingerprint=taxonomy_fingerprint(snap.taxonomy_nodes, snap.merchant_aliases),
        additions=additions,
        changes=tuple(changes),
    )


def _change(tid, purpose, flow=None, tags=(), merchant=None) -> LabelChange:
    return LabelChange(tid, purpose, flow, tuple(tags), merchant)


def _codes(issues):
    return [issue.code for issue in issues]


def _labels_by_id(path: Path) -> dict[str, list[TransactionLabel]]:
    out: dict[str, list[TransactionLabel]] = {}
    for label in read_snapshot(path).transaction_labels:
        out.setdefault(label.transaction_id, []).append(label)
    return out


def test_relabel_replaces_purpose_flow_and_tags(tmp_path):
    path = _workbook(tmp_path)
    before = _labels_by_id(path)
    change_set = _set(path, [_change("tx-jan-groceries", "dining", None, ("t1",))])

    result = apply_label_changes(path, change_set, confirmed=True)

    assert result.success, result.issues
    after = _labels_by_id(path)
    assert set(after["tx-jan-groceries"]) == {
        TransactionLabel("tx-jan-groceries", "purpose", "dining", "manual", "owner-approved"),
        TransactionLabel("tx-jan-groceries", "tag", "t1", "manual", "owner-approved"),
    }
    assert len(after["tx-jan-groceries"]) == 2
    assert after["tx-jan-salary"] == before["tx-jan-salary"]
    assert after["tx-feb-rent"] == before["tx-feb-rent"]
    snap = read_snapshot(path)
    assert not [i for i in snap.issues if i.severity == "error"]
    assert not [i for i in validate_excel_classification(snap) if i.severity == "error"]

    sheet = load_workbook(path)["Transaction Labels"]
    assert sheet.tables["TransactionLabelsTable"].ref == "A1:E5"
    rows = [tuple(c.value for c in row) for row in sheet.iter_rows(min_row=2, max_col=5)]
    assert [r for r in rows if any(v is not None for v in r)] == [
        ("tx-jan-salary", "purpose", "salary", "manual", "owner-approved"),
        ("tx-feb-rent", "purpose", "dining", "manual", "owner-approved"),
        ("tx-jan-groceries", "purpose", "dining", "manual", "owner-approved"),
        ("tx-jan-groceries", "tag", "t1", "manual", "owner-approved"),
    ]
    assert sheet.max_row <= 7 and all(v is None for r in rows[4:] for v in r)


def test_label_changes_with_new_purpose_and_merchant(tmp_path):
    path = _workbook(tmp_path)
    book = load_workbook(path)
    book["February"]["C4"] = "Synthetic Groceries!"
    book.save(path)
    purpose_id, merchant_id = f"purpose-{uuid.uuid4().hex}", f"merchant-{uuid.uuid4().hex}"
    additions = TaxonomyAdditions(
        nodes=(TaxonomyNode(purpose_id, "purpose", "Market", None, True),),
        merchants=(Merchant(merchant_id, "Corner Shop", True),),
    )
    change_set = _set(path, [
        _change("tx-jan-groceries", purpose_id, "expense", (), merchant_id),
        _change("tx-feb-rent", purpose_id, "expense", (), merchant_id),
    ], additions)

    assert check_label_changes(path, change_set) == ()
    result = apply_label_changes(path, change_set, confirmed=True)

    assert result.success, result.issues
    snap = read_snapshot(path)
    assert purpose_id in {n.label_id for n in snap.taxonomy_nodes}
    assert merchant_id in {m.merchant_id for m in snap.merchants}
    aliases = [a for a in snap.merchant_aliases if a.merchant_id == merchant_id]
    assert len(aliases) == 1
    assert aliases[0].normalized_pattern == "synthetic groceries"
    assert aliases[0].match_type == "exact" and aliases[0].active
    labels = _labels_by_id(path)
    for tid in ("tx-jan-groceries", "tx-feb-rent"):
        assert {(l.dimension, l.label_id) for l in labels[tid]} == {("purpose", purpose_id), ("flow", "expense")}


def test_drafts_only_change_set_writes_drafts(tmp_path):
    path = _workbook(tmp_path)
    tag_id = f"tag-{uuid.uuid4().hex}"
    change_set = _set(path, [], TaxonomyAdditions(nodes=(TaxonomyNode(tag_id, "tag", "Trip", None, True),)))
    before = read_snapshot(path).transaction_labels

    result = apply_label_changes(path, change_set, confirmed=True)

    assert result.success, result.issues
    snap = read_snapshot(path)
    assert tag_id in {n.label_id for n in snap.taxonomy_nodes}
    assert snap.transaction_labels == before


def test_invalid_draft_blocks_write(tmp_path):
    path = _workbook(tmp_path)
    change_set = _set(path, [_change("tx-jan-groceries", "dining")],
                      TaxonomyAdditions(nodes=(TaxonomyNode(f"tag-{uuid.uuid4().hex}", "tag", "=HYPERLINK(1)", None, True),)))
    fingerprint = workbook_fingerprint(path)

    result = apply_label_changes(path, change_set, confirmed=True)

    assert not result.success
    assert "invalid_name" in _codes(result.issues)
    assert workbook_fingerprint(path) == fingerprint


def test_stale_fingerprint_writes_nothing(tmp_path):
    path = _workbook(tmp_path)
    change_set = _set(path, [_change("tx-jan-groceries", "dining")])
    stale = LabelChangeSet("not-current", change_set.taxonomy_fingerprint, change_set.additions, change_set.changes)
    stale_taxonomy = LabelChangeSet(change_set.source_fingerprint, "not-current", change_set.additions, change_set.changes)
    fingerprint = workbook_fingerprint(path)

    assert _codes(check_label_changes(path, stale)) == ["stale_change"]
    assert _codes(check_label_changes(path, stale_taxonomy)) == ["stale_change"]
    result = apply_label_changes(path, stale, confirmed=True)
    assert not result.success and _codes(result.issues) == ["stale_change"]
    assert workbook_fingerprint(path) == fingerprint


def test_unknown_and_duplicate_transactions(tmp_path):
    path = _workbook(tmp_path)
    change_set = _set(path, [
        _change("tx-missing", "dining"),
        _change("tx-jan-groceries", "dining"),
        _change("tx-jan-groceries", "groceries"),
    ])

    codes = _codes(check_label_changes(path, change_set))

    assert "unknown_transaction" in codes
    assert "duplicate_change" in codes


def test_too_many_changes(tmp_path):
    path = _workbook(tmp_path)
    change_set = _set(path, [_change("tx-jan-groceries", "dining")] * 5001)

    assert _codes(check_label_changes(path, change_set)) == ["too_many_changes"]


def test_no_changes(tmp_path):
    path = _workbook(tmp_path)

    assert _codes(check_label_changes(path, _set(path, []))) == ["no_changes"]


def test_merchant_alias_conflict(tmp_path):
    path = _workbook(tmp_path, aliases=[("alias_existing", "m1", "synthetic groceries", "exact", True)])
    change_set = _set(path, [_change("tx-jan-groceries", "dining", merchant="m2")])

    assert "merchant_alias_conflict" in _codes(check_label_changes(path, change_set))


def test_existing_identical_alias_is_reused(tmp_path):
    path = _workbook(tmp_path, aliases=[("alias_existing", "m1", "synthetic groceries", "exact", True)])
    change_set = _set(path, [_change("tx-jan-groceries", "dining", merchant="m1")])

    result = apply_label_changes(path, change_set, confirmed=True)

    assert result.success, result.issues
    assert len(read_snapshot(path).merchant_aliases) == 1


def test_purpose_required(tmp_path):
    path = _workbook(tmp_path)
    change_set = _set(path, [_change("tx-jan-groceries", "")])

    assert "purpose_required" in _codes(check_label_changes(path, change_set))


def test_check_mode_writes_nothing(tmp_path):
    path = _workbook(tmp_path)
    fingerprint = workbook_fingerprint(path)

    assert check_label_changes(path, _set(path, [_change("tx-jan-groceries", "dining", "expense", ("t2",), "m1")])) == ()
    assert workbook_fingerprint(path) == fingerprint


def test_apply_requires_confirmation(tmp_path):
    path = _workbook(tmp_path)
    fingerprint = workbook_fingerprint(path)

    result = apply_label_changes(path, _set(path, [_change("tx-jan-groceries", "dining")]), confirmed=False)

    assert not result.success
    assert _codes(result.issues) == ["confirmation_required"]
    assert workbook_fingerprint(path) == fingerprint


def test_same_description_with_different_merchants_conflicts(tmp_path):
    path = _workbook(tmp_path)
    book = load_workbook(path)
    book["February"]["C4"] = "Synthetic Groceries!"
    book.save(path)
    before = workbook_fingerprint(path)
    change_set = _set(path, [
        _change("tx-jan-groceries", "dining", merchant="m1"),
        _change("tx-feb-rent", "dining", merchant="m2"),
    ])

    assert "merchant_alias_conflict" in _codes(check_label_changes(path, change_set))
    result = apply_label_changes(path, change_set, confirmed=True)
    assert not result.success and workbook_fingerprint(path) == before


def test_purpose_that_gains_a_draft_child_is_no_longer_a_leaf(tmp_path):
    path = _workbook(tmp_path)
    child = f"purpose-{uuid.uuid4().hex}"
    additions = TaxonomyAdditions(nodes=(TaxonomyNode(child, "purpose", "Snacks", "dining", True),))
    # tx-feb-rent holds dining, so dining keeps its labels: the server refuses the child.
    blocked = _set(path, [_change("tx-jan-groceries", "dining")], additions)
    assert "parent_has_labels" in _codes(check_label_changes(path, blocked))

    # A leaf without labels that gains a draft child cannot itself be chosen in the same request.
    book = load_workbook(path)
    append_table_rows(book, "Taxonomy", "TaxonomyTable", TAX, [dict(zip(TAX, ("misc", "purpose", "Misc", None, True)))])
    book.save(path)
    additions = TaxonomyAdditions(nodes=(TaxonomyNode(child, "purpose", "Snacks", "misc", True),))
    onto_parent = _set(path, [_change("tx-jan-groceries", "misc")], additions)
    assert "purpose_not_leaf" in _codes(check_label_changes(path, onto_parent))
    onto_child = _set(path, [_change("tx-jan-groceries", child)], additions)
    assert check_label_changes(path, onto_child) == ()
