from finance_workflow.categories import CategoryRule, suggest_category
from tests.fixtures.category_rules import APPROVED_RULES, WORKBOOK_CATEGORIES


def test_exact_approved_rule_suggests_existing_category() -> None:
    suggestion = suggest_category("SUPERMARKET", APPROVED_RULES, WORKBOOK_CATEGORIES)

    assert suggestion.category == "Food"
    assert suggestion.rule == APPROVED_RULES[0]
    assert "exact" in suggestion.reason.lower()


def test_category_not_in_workbook_is_rejected() -> None:
    rules = (CategoryRule(pattern="SHOP", category="Shopping", match_type="exact"),)

    suggestion = suggest_category("SHOP", rules, WORKBOOK_CATEGORIES)

    assert suggestion.category is None
    assert suggestion.rule is None
    assert "workbook" in suggestion.reason.lower()


def test_unmatched_description_needs_review() -> None:
    suggestion = suggest_category("UNKNOWN MERCHANT", APPROVED_RULES, WORKBOOK_CATEGORIES)

    assert suggestion.category is None
    assert suggestion.rule is None
    assert "review" in suggestion.reason.lower()


def test_conflicting_rules_need_review() -> None:
    rules = (
        CategoryRule(pattern="SAF", category="Utilities", match_type="prefix"),
        CategoryRule(pattern="SAFARICOM", category="Transport", match_type="prefix"),
    )

    suggestion = suggest_category("SAFARICOM DATA", rules, WORKBOOK_CATEGORIES)

    assert suggestion.category is None
    assert suggestion.rule is None
    assert "conflict" in suggestion.reason.lower()
