"""Category-budget endpoints: overview, set, change, remove (ADR 0041).

- ``GET /budgets`` — every budget against one period (the client sends its
  local month bounds, as it does for ``GET /dashboard/summary``).
- ``POST /budgets`` — budget a category.
- ``POST /budgets/{id}/amount`` — change the monthly cap.
- ``DELETE /budgets/{id}`` — stop budgeting the category.

Data safety (``docs/engineering.md``): these handlers log only ids and
counts — never amounts.
"""

from datetime import UTC, date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from traccio.api.deps import (
    current_meal_vouchers_enabled,
    current_tracking_start,
    current_user_id,
    load_or_404,
)
from traccio.api.schemas.budgets import (
    BudgetAmountRequest,
    BudgetCreateRequest,
    BudgetOverviewResponse,
    BudgetResponse,
)
from traccio.core.config import get_settings
from traccio.core.logging import get_logger
from traccio.db.repositories import (
    category_budget_exists,
    create_category_budget,
    delete_category_budget,
    get_category,
    set_category_budget_amount,
)
from traccio.db.session import get_session
from traccio.domain.budgets import CategoryBudget
from traccio.services.budgets import budget_overview

logger = get_logger(__name__)

router = APIRouter()


@router.get("/budgets", response_model=BudgetOverviewResponse)
def list_budgets(
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[UUID, Depends(current_user_id)],
    start: Annotated[datetime, Query()],
    end: Annotated[datetime, Query()],
    tracking_start: Annotated[date | None, Depends(current_tracking_start)] = None,
    meal_vouchers_enabled: Annotated[bool, Depends(current_meal_vouchers_enabled)] = False,
) -> BudgetOverviewResponse:
    """Measure every budget against ``[start, end)``.

    Spending is the dashboard's own figure for the same period and category
    (see :mod:`traccio.services.budgets`), in the base currency.

    Parameters
    ----------
    session : Session
        Request-scoped database session.
    user_id : UUID
        The user whose budgets to read.
    start : datetime
        Inclusive start of the period.
    end : datetime
        Exclusive end of the period.
    tracking_start : date or None
        The user's tracking-start floor.
    meal_vouchers_enabled : bool
        Whether voucher-account spending is left out.

    Returns
    -------
    BudgetOverviewResponse
        The budgets, most used first.

    Raises
    ------
    HTTPException
        422 ``invalid_period`` if ``end`` is not after ``start``.
    """
    if end <= start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="invalid_period"
        )
    overview = budget_overview(
        session,
        user_id=user_id,
        start=start,
        end=end,
        base_currency=get_settings().fx_base_currency,
        tracking_start=tracking_start,
        meal_vouchers_enabled=meal_vouchers_enabled,
    )
    logger.info("budgets.list", count=len(overview.progress))
    return BudgetOverviewResponse.from_overview(overview)


@router.post("/budgets", response_model=BudgetResponse, status_code=status.HTTP_201_CREATED)
def create_budget(
    body: BudgetCreateRequest,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[UUID, Depends(current_user_id)],
) -> BudgetResponse:
    """Budget a category, in the base currency.

    Parameters
    ----------
    body : BudgetCreateRequest
        The category and its monthly cap.
    session : Session
        Request-scoped database session.
    user_id : UUID
        The user setting it.

    Returns
    -------
    BudgetResponse
        The new budget, not yet measured (``spent`` is 0).

    Raises
    ------
    HTTPException
        404 if the category is unknown or not the caller's; 409
        ``already_budgeted`` if it already has a budget.
    """
    load_or_404(
        lambda: get_category(session, user_id=user_id, category_id=body.category_id),
        detail="unknown category",
    )
    if category_budget_exists(session, user_id=user_id, category_id=body.category_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="already_budgeted")
    now = datetime.now(UTC)
    budget = create_category_budget(
        session,
        budget=CategoryBudget(
            user_id=user_id,
            category_id=body.category_id,
            amount=body.amount,
            currency=get_settings().fx_base_currency,
            created_at=now,
            updated_at=now,
        ),
    )
    session.commit()
    logger.info("budgets.create", budget_id=str(budget.id))
    return BudgetResponse.unspent(budget)


@router.post("/budgets/{budget_id}/amount", response_model=BudgetResponse)
def set_budget_amount(
    budget_id: UUID,
    body: BudgetAmountRequest,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[UUID, Depends(current_user_id)],
) -> BudgetResponse:
    """Change a budget's monthly cap. ``404`` if unknown or not the caller's.

    Parameters
    ----------
    budget_id : UUID
        The budget to change.
    body : BudgetAmountRequest
        The new cap.
    session : Session
        Request-scoped database session.
    user_id : UUID
        The user the budget belongs to.

    Returns
    -------
    BudgetResponse
        The updated budget, not yet measured (``spent`` is 0).
    """
    budget = load_or_404(
        lambda: set_category_budget_amount(
            session,
            user_id=user_id,
            budget_id=budget_id,
            amount=body.amount,
            now=datetime.now(UTC),
        ),
        detail="unknown budget",
    )
    session.commit()
    logger.info("budgets.set_amount", budget_id=str(budget_id))
    return BudgetResponse.unspent(budget)


@router.delete("/budgets/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_budget(
    budget_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[UUID, Depends(current_user_id)],
) -> None:
    """Stop budgeting a category. ``404`` if unknown or not the caller's.

    Parameters
    ----------
    budget_id : UUID
        The budget to remove.
    session : Session
        Request-scoped database session.
    user_id : UUID
        The user the budget belongs to.
    """
    if not delete_category_budget(session, user_id=user_id, budget_id=budget_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="unknown budget")
    session.commit()
    logger.info("budgets.delete", budget_id=str(budget_id))
