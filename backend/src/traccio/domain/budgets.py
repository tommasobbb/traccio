"""Category budgets: a monthly spending cap per category (ADR 0041).

A *budget* is a fixed amount the user means to spend at most in one category
each calendar month. It carries no period: the same amount applies to every
month until changed, and nothing rolls over — each month starts from zero.

Progress is **derived, never stored**: "spent" is read from the same
``by_category`` partition Panoramica shows (:func:`traccio.domain.dashboard.summarize`),
so both screens always agree. A budget on a root category reads the root's
rollup (its own movements plus every child's); a budget on a child reads that
child alone.

This module is pure (no I/O) and imports nothing outside ``domain/``.
"""

from collections.abc import Sequence
from datetime import datetime
from fractions import Fraction
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from traccio.domain.dashboard import CategoryGroupSummary


class CategoryBudget(BaseModel):
    """The monthly spending cap the user set on one category.

    At most one per ``(user_id, category_id)``.

    Attributes
    ----------
    id : UUID
        Primary key.
    user_id : UUID
        Owning user.
    category_id : UUID
        The budgeted category, root or child.
    amount : int
        The monthly cap, positive minor units.
    currency : str
        ISO 4217 code of ``amount`` — the base currency at creation.
    created_at : datetime
        When it was set (UTC).
    updated_at : datetime
        When ``amount`` last changed (UTC).
    """

    model_config = ConfigDict(extra="forbid")

    id: UUID = Field(default_factory=uuid4)
    user_id: UUID
    category_id: UUID
    amount: PositiveInt
    currency: str
    created_at: datetime
    updated_at: datetime


class BudgetProgress(BaseModel):
    """A budget against one period's spending.

    Attributes
    ----------
    budget : CategoryBudget
        The budget.
    spent : int
        The category's spending in the period, positive minor units.
    remaining : int
        ``amount - spent``; negative once over.
    over : bool
        Whether ``spent`` exceeds the budget.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    budget: CategoryBudget
    spent: int
    remaining: int
    over: bool


def spending_by_category(by_category: Sequence[CategoryGroupSummary]) -> dict[UUID, int]:
    """Flatten a ``by_category`` partition into ``{category_id: spending}``.

    A root maps to its rollup, a child to its own spending; the "no category"
    group (``category_id is None``) is dropped.

    Parameters
    ----------
    by_category : Sequence[CategoryGroupSummary]
        One currency's category partition.

    Returns
    -------
    dict[UUID, int]
        Positive spending, in minor units, per category that had any movement.
    """
    spending: dict[UUID, int] = {}
    for group in by_category:
        if group.category_id is not None:
            spending[group.category_id] = group.spending.amount
        for child in group.children:
            spending[child.category_id] = child.spending.amount
    return spending


def budget_progress(
    budgets: Sequence[CategoryBudget], by_category: Sequence[CategoryGroupSummary]
) -> list[BudgetProgress]:
    """Measure each budget against a period's category spending.

    ``by_category`` must be the partition for the budgets' currency. A
    category with no movement in the period counts as zero spent.

    Parameters
    ----------
    budgets : Sequence[CategoryBudget]
        The user's budgets.
    by_category : Sequence[CategoryGroupSummary]
        The period's category partition in the budgets' currency.

    Returns
    -------
    list[BudgetProgress]
        One entry per budget, most used first (``spent / amount`` descending),
        ties broken by category id so the order is stable.
    """
    spending = spending_by_category(by_category)
    progress = []
    for budget in budgets:
        spent = spending.get(budget.category_id, 0)
        progress.append(
            BudgetProgress(
                budget=budget,
                spent=spent,
                remaining=budget.amount - spent,
                over=spent > budget.amount,
            )
        )
    progress.sort(key=lambda p: (-Fraction(p.spent, p.budget.amount), str(p.budget.category_id)))
    return progress
