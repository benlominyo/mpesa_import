from finance_workflow.label_groups import build_label_groups
from finance_workflow.models import LedgerTransaction, WorkbookSnapshot
from finance_workflow.taxonomy import MerchantAlias, TaxonomyNode, TransactionLabel

NODES = (
    TaxonomyNode("purpose", "purpose", "Purpose", None, True),
    TaxonomyNode("purpose_food", "purpose", "Food", "purpose", True),
    TaxonomyNode("purpose_util", "purpose", "Utilities", "purpose", True),
)


def tx(tid, desc, expense=10.0, date="2026-01-05"):
    return LedgerTransaction("2026-01", date, desc, None, None, expense, None, "2026-01", 4, "2026-01", tid)


def lab(tid, label, status="owner-approved", dim="purpose"):
    return TransactionLabel(tid, dim, label, "manual", status)


def snap(txs, labels=(), aliases=()):
    return WorkbookSnapshot("s.xlsx", "fp", transactions=tuple(txs), taxonomy_nodes=NODES,
                            transaction_labels=tuple(labels), merchant_aliases=tuple(aliases))


def base():
    return snap(
        [tx("a1", "NAIVAS SUPERMARKET 123", 1.5, "2026-01-03"), tx("a2", "NAIVAS SUPERMARKET 123"),
         tx("a3", "NAIVAS SUPERMARKET 123", date="2026-02-01"), tx("a4", "Naivas  Supermarket-123"),
         tx("k1", "KPLC TOKEN"), tx("k2", "KPLC TOKEN")],
        [lab("k1", "purpose_util")],
    )


def test_groups_by_normalized_description():
    groups, skipped = build_label_groups(base(), include_suggestions=False)
    assert skipped == 0 and len(groups) == 2
    nv = next(g for g in groups if g.sample_description.startswith("NAIVAS"))
    assert nv.count == 4 and nv.expense_minor == 3150 and len(nv.group_key) == 16
    assert nv.first_date_iso == "2026-01-03" and nv.last_date_iso == "2026-02-01"


def test_status_and_uniform_values():
    groups, _ = build_label_groups(base(), include_suggestions=False)
    kplc = next(g for g in groups if g.sample_description == "KPLC TOKEN")
    assert kplc.status == "partial" and kplc.purpose_leaf_id is None and not kplc.mixed
    s = snap([tx("k1", "KPLC"), tx("k2", "KPLC")], [lab("k1", "purpose_util"), lab("k2", "purpose_util")])
    g = build_label_groups(s, include_suggestions=False)[0][0]
    assert g.status == "labeled" and g.purpose_leaf_id == "purpose_util"
    s = snap([tx("k1", "KPLC"), tx("k2", "KPLC")], [lab("k1", "purpose_util"), lab("k2", "purpose_food")])
    g = build_label_groups(s, include_suggestions=False)[0][0]
    assert g.mixed and g.purpose_leaf_id is None and g.status == "labeled"


def test_rows_without_id_counted_not_grouped():
    s = snap([tx(None, "X"), tx("a", "Y")])
    groups, skipped = build_label_groups(s, include_suggestions=False)
    assert skipped == 1 and len(groups) == 1


def test_alias_rule_suggestion():
    alias = MerchantAlias("al1", "m_naivas", "naivas supermarket 123", "exact", True)
    groups, _ = build_label_groups(snap(base().transactions, base().transaction_labels, [alias]))
    nv = next(g for g in groups if g.sample_description.startswith("NAIVAS"))
    assert nv.suggestion.merchant_id == "m_naivas" and nv.suggestion.assignment_method == "approved_rule"
    assert nv.merchant_id == "m_naivas"


def test_no_model_gives_abstention():
    s = snap([tx("a", "ZZZ")])
    g = build_label_groups(s)[0][0]
    assert g.suggestion is None and g.abstention_reason


def test_sort_order():
    s = snap([tx("l1", "LAB"), tx("p1", "PAR"), tx("p2", "PAR"), tx("u1", "UNL"), tx("u2", "UNL"), tx("u3", "ABC")],
             [lab("l1", "purpose_food"), lab("p1", "purpose_food")])
    order = [g.sample_description for g in build_label_groups(s, include_suggestions=False)[0]]
    assert order == ["UNL", "ABC", "PAR", "LAB"]


def _spy(monkeypatch):
    calls = []
    monkeypatch.setattr("finance_workflow.label_groups.fit_review_model", lambda s: calls.append(1))
    return calls


def test_labeled_groups_skip_model_fit(monkeypatch):
    calls = _spy(monkeypatch)
    s = snap([tx("a", "A")], [lab("a", "purpose_food")])
    groups, _ = build_label_groups(s)
    assert calls == [] and groups[0].suggestion is None
    build_label_groups(snap([tx("a", "A"), tx("b", "B")], [lab("a", "purpose_food")]))
    assert calls == [1]


def test_flow_uniformity():
    t = [tx("a", "A"), tx("b", "A")]
    same = snap(t, [lab("a", "f1", dim="flow"), lab("b", "f1", dim="flow")])
    assert build_label_groups(same, include_suggestions=False)[0][0].flow_id == "f1"
    diff = snap(t, [lab("a", "f1", dim="flow"), lab("b", "f2", dim="flow")])
    assert build_label_groups(diff, include_suggestions=False)[0][0].flow_id is None


def test_tag_ids_sorted_intersection():
    s = snap([tx("a", "A"), tx("b", "A")], [
        lab("a", "t2", dim="tag"), lab("a", "t1", dim="tag"),
        lab("b", "t1", dim="tag"), lab("b", "t3", dim="tag")])
    assert build_label_groups(s, include_suggestions=False)[0][0].tag_ids == ("t1",)
    s = snap([tx("a", "A")], [lab("a", "t2", dim="tag"), lab("a", "t1", dim="tag")])
    assert build_label_groups(s, include_suggestions=False)[0][0].tag_ids == ("t1", "t2")


def test_ambiguous_alias_leaves_merchant_unset():
    aliases = [MerchantAlias("1", "m1", "a", "exact", True), MerchantAlias("2", "m2", "a", "prefix", True)]
    g = build_label_groups(snap([tx("a", "A")], aliases=aliases), include_suggestions=False)[0][0]
    assert g.merchant_id is None


def test_none_amount_and_date():
    rows = [LedgerTransaction("m", None, "A", None, None, None, None, "s", 1, None, "a"),
            tx("b", "A", 2.0, "2026-03-01")]
    g = build_label_groups(snap(rows), include_suggestions=False)[0][0]
    assert (g.income_minor, g.expense_minor) == (0, 200)
    assert g.first_date_iso == g.last_date_iso == "2026-03-01"


def test_empty_descriptions_form_one_group():
    s = snap([tx("a", "  "), tx("b", ""), tx("c", "X")])
    groups, _ = build_label_groups(s, include_suggestions=False)
    empty = [g for g in groups if g.count == 2]
    assert len(empty) == 1 and empty[0].sample_description == ""
    assert empty[0].bulk_labelable is False
    assert all(g.bulk_labelable for g in groups if g.count == 1)
