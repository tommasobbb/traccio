"""Tests for :mod:`traccio.domain.budgets`: budgets measured against spending.

Values are synthetic (see ``docs/engineering.md``).
"""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from traccio.domain.budgets import CategoryBudget, budget_progress, spending_by_category
from traccio.domain.dashboard import CategoryGroupSummary, CategorySummary
from traccio.domain.money import Money

_NOW = datetime(2026, 9, 1, tzinfo=UTC)
_USER = uuid4()


def _eur(amount: int) -> Money:
    return Money(amount=amount, currency="EUR")


def _budget(category_id: UUID, amount: int) -> CategoryBudget:
    return CategoryBudget(
        user_id=_USER,
        category_id=category_id,
        amount=amount,
        currency="EUR",
        created_at=_NOW,
        updated_at=_NOW,
    )


def _child(category_id: UUID, spending: int) -> CategorySummary:
    return CategorySummary(
        category_id=category_id, spending=_eur(spending), income=_eur(0), transaction_count=1
    )


def _group(
    category_id: UUID | None, direct: int, children: tuple[CategorySummary, ...] = ()
) -> CategoryGroupSummary:
    total = direct + sum(c.spending.amount for c in children)
    return CategoryGroupSummary(
        category_id=category_id,
        spending=_eur(total),
        income=_eur(0),
        transaction_count=1 + len(children),
        direct_spending=_eur(direct),
        direct_income=_eur(0),
        direct_transaction_count=1,
        children=children,
    )


def test_a_root_budget_reads_the_rollup_and_a_child_budget_reads_the_child() -> None:
    food, groceries, restaurants = uuid4(), uuid4(), uuid4()
    by_category = (
        _group(food, 1000, (_child(groceries, 3000), _child(restaurants, 2000))),
        _group(None, 700),
    )

    assert spending_by_category(by_category) == {food: 6000, groceries: 3000, restaurants: 2000}

    progress = {
        p.budget.category_id: p
        for p in budget_progress([_budget(food, 10000), _budget(restaurants, 1500)], by_category)
    }
    assert progress[food].spent == 6000
    assert progress[food].remaining == 4000
    assert not progress[food].over
    assert progress[restaurants].spent == 2000
    assert progress[restaurants].remaining == -500
    assert progress[restaurants].over


def test_a_category_with_no_movement_has_spent_nothing() -> None:
    [progress] = budget_progress([_budget(uuid4(), 5000)], ())

    assert progress.spent == 0
    assert progress.remaining == 5000
    assert not progress.over


def test_spending_exactly_the_budget_is_not_over() -> None:
    category = uuid4()
    [progress] = budget_progress([_budget(category, 5000)], (_group(category, 5000),))

    assert progress.remaining == 0
    assert not progress.over


def test_budgets_are_sorted_most_used_first() -> None:
    low, high, over = uuid4(), uuid4(), uuid4()
    by_category = (_group(low, 100), _group(high, 900), _group(over, 3000))

    ordered = budget_progress(
        [_budget(low, 1000), _budget(high, 1000), _budget(over, 2000)], by_category
    )

    assert [p.budget.category_id for p in ordered] == [over, high, low]


def test_a_budget_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        _budget(uuid4(), 0)
