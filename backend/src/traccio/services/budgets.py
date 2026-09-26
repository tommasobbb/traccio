"""Budget overview: each budget against one period's spending (ADR 0041).

"Spent" is read from the same pipeline as ``GET /dashboard/summary``, so the
Budget screen and Panoramica never disagree about a category's spending:

1. the period is raised to the tracking-start floor (ADR 0024);
2. advances count only the user's share (``spending_shares``);
3. meal-voucher spend is left out when that setting is on (ADR 0029);
4. :func:`~traccio.domain.dashboard.summarize` partitions by category.

Budgets are in the base currency. Only movements in that currency count in
this first version; any other currency the period contains is reported back
instead of being silently dropped, so the client can say so.
"""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from traccio.db.repositories import (
    list_accounts,
    list_categories,
    list_category_budgets,
    list_transactions_in_period,
)
from traccio.domain.budgets import BudgetProgress, budget_progress
from traccio.domain.dashboard import (
    CurrencySummary,
    split_meal_voucher_transactions,
    summarize,
)
from traccio.domain.enums import AccountKind
from traccio.domain.tracking import clamp_period_start
from traccio.services.advance_shares import fetch_advance_pool
from traccio.services.advances import spending_shares


class BudgetOverview(BaseModel):
    """Every budget measured against one period.

    Attributes
    ----------
    currency : str
        The currency budgets and spending are expressed in.
    progress : tuple[BudgetProgress, ...]
        One entry per budget, most used first.
    excluded_currencies : tuple[str, ...]
        Other currencies with spending in the period, not counted, sorted.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    currency: str
    progress: tuple[BudgetProgress, ...]
    excluded_currencies: tuple[str, ...]


def budget_overview(
    session: Session,
    *,
    user_id: UUID,
    start: datetime,
    end: datetime,
    base_currency: str,
    tracking_start: date | None,
    meal_vouchers_enabled: bool,
) -> BudgetOverview:
    """Measure the user's budgets against ``[start, end)``.

    Parameters
    ----------
    session : Session
        Active database session.
    user_id : UUID
        The user whose budgets and spending to read.
    start : datetime
        Inclusive start of the period (the client's local month start).
    end : datetime
        Exclusive end of the period.
    base_currency : str
        The currency budgets are set in.
    tracking_start : date or None
        The user's tracking-start floor.
    meal_vouchers_enabled : bool
        Whether voucher-account spending is left out, as on the dashboard.

    Returns
    -------
    BudgetOverview
        The budgets' progress plus any currency that was not counted.
    """
    budgets = [
        budget
        for budget in list_category_budgets(session, user_id)
        if budget.currency == base_currency
    ]
    clamped_start = clamp_period_start(start, tracking_start)
    if not budgets or (clamped_start is not None and clamped_start >= end):
        return BudgetOverview(
            currency=base_currency,
            progress=tuple(budget_progress(budgets, ())),
            excluded_currencies=(),
        )

    found = list_transactions_in_period(session, user_id, start=clamped_start, end=end)
    advance_by_tx, reimbursed_by_advance = fetch_advance_pool(session, user_id=user_id)
    shares = spending_shares(found, advance_by_tx=advance_by_tx, reimbursed=reimbursed_by_advance)

    voucher_account_ids = (
        {
            account.id
            for account in list_accounts(session, user_id)
            if account.kind is AccountKind.VOUCHER
        }
        if meal_vouchers_enabled
        else set()
    )
    found, _ = split_meal_voucher_transactions(found, voucher_account_ids=voucher_account_ids)

    parents = {category.id: category.parent_id for category in list_categories(session, user_id)}
    summaries = summarize(found, advance_shares=shares, parents=parents)
    base = next((s for s in summaries if s.currency == base_currency), None)
    return BudgetOverview(
        currency=base_currency,
        progress=tuple(budget_progress(budgets, base.by_category if base else ())),
        excluded_currencies=_excluded(summaries, base_currency),
    )


def _excluded(summaries: Sequence[CurrencySummary], base_currency: str) -> tuple[str, ...]:
    """Currencies other than the base one that had spending in the period."""
    return tuple(
        sorted(
            s.currency for s in summaries if s.currency != base_currency and s.spending.amount > 0
        )
    )
