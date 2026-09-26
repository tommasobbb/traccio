"""Request and response schemas for the category-budget endpoints (ADR 0041).

Every amount is a **positive** magnitude in minor units — a cap and what was
spent against it — unlike ``TransactionResponse``, whose outflows are
negative. ``remaining`` is the one signed figure: negative once over budget.
"""

from uuid import UUID

from pydantic import BaseModel, Field

from traccio.domain.budgets import BudgetProgress, CategoryBudget
from traccio.services.budgets import BudgetOverview


class BudgetResponse(BaseModel):
    """One budget measured against the requested period.

    Attributes
    ----------
    id : UUID
        The budget.
    category_id : UUID
        The budgeted category, root or child.
    amount : int
        The monthly cap, positive minor units.
    currency : str
        ISO 4217 code of every figure.
    spent : int
        The category's spending in the period, positive minor units.
    remaining : int
        ``amount - spent``; negative once over.
    over : bool
        Whether ``spent`` exceeds ``amount``.
    """

    id: UUID
    category_id: UUID
    amount: int
    currency: str
    spent: int
    remaining: int
    over: bool

    @classmethod
    def from_progress(cls, progress: BudgetProgress) -> "BudgetResponse":
        """Build from a domain :class:`BudgetProgress`."""
        return cls(
            id=progress.budget.id,
            category_id=progress.budget.category_id,
            amount=progress.budget.amount,
            currency=progress.budget.currency,
            spent=progress.spent,
            remaining=progress.remaining,
            over=progress.over,
        )

    @classmethod
    def unspent(cls, budget: CategoryBudget) -> "BudgetResponse":
        """A just-written budget, before any period is measured against it."""
        return cls(
            id=budget.id,
            category_id=budget.category_id,
            amount=budget.amount,
            currency=budget.currency,
            spent=0,
            remaining=budget.amount,
            over=False,
        )


class BudgetOverviewResponse(BaseModel):
    """``GET /budgets``: every budget against one period.

    Attributes
    ----------
    currency : str
        The base currency budgets and spending are expressed in.
    budgets : list[BudgetResponse]
        Most used first.
    excluded_currencies : list[str]
        Other currencies with spending in the period, not counted.
    """

    currency: str
    budgets: list[BudgetResponse]
    excluded_currencies: list[str]

    @classmethod
    def from_overview(cls, overview: BudgetOverview) -> "BudgetOverviewResponse":
        """Build from a service :class:`BudgetOverview`."""
        return cls(
            currency=overview.currency,
            budgets=[BudgetResponse.from_progress(p) for p in overview.progress],
            excluded_currencies=list(overview.excluded_currencies),
        )


class BudgetCreateRequest(BaseModel):
    """``POST /budgets`` body.

    Attributes
    ----------
    category_id : UUID
        The category to budget.
    amount : int
        The monthly cap, positive minor units.
    """

    category_id: UUID
    amount: int = Field(gt=0)


class BudgetAmountRequest(BaseModel):
    """``POST /budgets/{id}/amount`` body.

    Attributes
    ----------
    amount : int
        The new monthly cap, positive minor units.
    """

    amount: int = Field(gt=0)
