"""Narrow, owner-approved category suggestions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Sequence


@dataclass(frozen=True)
class CategoryRule:
    """One explicitly approved exact or prefix category match."""

    pattern: str
    category: str
    match_type: Literal["exact", "prefix"]


@dataclass(frozen=True)
class CategorySuggestion:
    """A reviewable category suggestion, never an implicit approval."""

    category: str | None
    rule: CategoryRule | None
    reason: str


def _normalized(value: str) -> str:
    return " ".join(value.strip().casefold().split())


def suggest_category(
    description: str,
    rules: Sequence[CategoryRule],
    workbook_categories: Sequence[str],
) -> CategorySuggestion:
    """Return a category only for a single, valid, approved rule match."""
    normalized_description = _normalized(description)
    valid_categories = {_normalized(category) for category in workbook_categories if category.strip()}
    category_by_normalized = {
        _normalized(category): category
        for category in workbook_categories
        if category.strip()
    }

    matches: list[CategoryRule] = []
    invalid_target_matched = False
    for rule in rules:
        pattern = _normalized(rule.pattern)
        category = _normalized(rule.category)
        if not pattern:
            continue

        if rule.match_type == "exact":
            matched = normalized_description == pattern
        elif rule.match_type == "prefix":
            matched = normalized_description.startswith(pattern)
        else:
            continue

        if not matched:
            continue

        if category not in valid_categories:
            invalid_target_matched = True
            continue
        matches.append(rule)

    if invalid_target_matched and not matches:
        return CategorySuggestion(
            category=None,
            rule=None,
            reason="Approved rule target is absent from the workbook category vocabulary; manual review is required.",
        )

    if not matches:
        return CategorySuggestion(
            category=None,
            rule=None,
            reason="No approved rule matched; manual category review is required.",
        )

    matched_categories = {_normalized(rule.category) for rule in matches}
    if len(matched_categories) > 1:
        return CategorySuggestion(
            category=None,
            rule=None,
            reason="Approved rules have conflicting category matches; manual review is required.",
        )

    # Multiple rules may match the same category. This is unambiguous; preserve
    # the first supplied rule as the review evidence.
    rule = matches[0]
    return CategorySuggestion(
        category=category_by_normalized[_normalized(rule.category)],
        rule=rule,
        reason=f"Matched approved {rule.match_type} rule '{rule.pattern}'",
    )
