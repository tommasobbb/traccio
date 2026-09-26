"""Category-budget queries (ADR 0041)."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from traccio.db.mappers import category_budget_to_row, row_to_category_budget
from traccio.db.models import CategoryBudgetRow
from traccio.domain.budgets import CategoryBudget


def _get_row(session: Session, *, user_id: UUID, budget_id: UUID) -> CategoryBudgetRow | None:
    """One of the user's budget rows, or ``None``."""
    return session.scalars(
        select(CategoryBudgetRow).where(
            CategoryBudgetRow.id == budget_id, CategoryBudgetRow.user_id == user_id
        )
    ).one_or_none()


def create_category_budget(session: Session, *, budget: CategoryBudget) -> CategoryBudget:
    """Persist a new budget.

    The caller checks :func:`category_budget_exists` first and owns the
    transaction boundary.

    Parameters
    ----------
    session : Session
        Active database session.
    budget : CategoryBudget
        The domain budget to store.

    Returns
    -------
    CategoryBudget
        The persisted budget.
    """
    row = category_budget_to_row(budget)
    session.add(row)
    return row_to_category_budget(row)


def list_category_budgets(session: Session, user_id: UUID) -> list[CategoryBudget]:
    """Return the user's budgets, oldest first.

    Parameters
    ----------
    session : Session
        Active database session.
    user_id : UUID
        Owner whose budgets to return; the query is scoped to it.

    Returns
    -------
    list[CategoryBudget]
        The budgets (empty if none).
    """
    rows = session.scalars(
        select(CategoryBudgetRow)
        .where(CategoryBudgetRow.user_id == user_id)
        .order_by(CategoryBudgetRow.created_at, CategoryBudgetRow.id)
    ).all()
    return [row_to_category_budget(row) for row in rows]


def category_budget_exists(session: Session, *, user_id: UUID, category_id: UUID) -> bool:
    """Return whether the user already budgets ``category_id``.

    Parameters
    ----------
    session : Session
        Active database session.
    user_id : UUID
        Owner; the query is scoped to it.
    category_id : UUID
        The category to check.

    Returns
    -------
    bool
        ``True`` if a budget exists for it.
    """
    return (
        session.scalars(
            select(CategoryBudgetRow.id).where(
                CategoryBudgetRow.user_id == user_id,
                CategoryBudgetRow.category_id == category_id,
            )
        ).first()
        is not None
    )


def set_category_budget_amount(
    session: Session, *, user_id: UUID, budget_id: UUID, amount: int, now: datetime
) -> CategoryBudget | None:
    """Change a budget's monthly amount.

    The caller owns the transaction boundary and commits.

    Parameters
    ----------
    session : Session
        Active database session.
    user_id : UUID
        Owner; a budget of another user is treated as unknown.
    budget_id : UUID
        The budget to change.
    amount : int
        The new cap, positive minor units.
    now : datetime
        The ``updated_at`` to record.

    Returns
    -------
    CategoryBudget or None
        The updated budget, or ``None`` if unknown or not the user's.
    """
    row = _get_row(session, user_id=user_id, budget_id=budget_id)
    if row is None:
        return None
    row.amount = amount
    row.updated_at = now
    return row_to_category_budget(row)


def delete_category_budget(session: Session, *, user_id: UUID, budget_id: UUID) -> bool:
    """Delete one of the user's budgets.

    The caller owns the transaction boundary and commits.

    Parameters
    ----------
    session : Session
        Active database session.
    user_id : UUID
        Owner; a budget of another user is treated as unknown.
    budget_id : UUID
        The budget to delete.

    Returns
    -------
    bool
        ``True`` if a row was deleted, ``False`` if unknown or not the user's.
    """
    row = _get_row(session, user_id=user_id, budget_id=budget_id)
    if row is None:
        return False
    session.delete(row)
    return True


def delete_budgets_for_category(session: Session, *, user_id: UUID, category_id: UUID) -> int:
    """Delete the budget on ``category_id``, if any, scoped by ``user_id``.

    Called from :func:`~traccio.db.repositories.delete_category`, alongside
    the category's rules: a budget on a deleted category means nothing. The
    caller owns the transaction boundary and commits.

    Parameters
    ----------
    session : Session
        Active database session.
    user_id : UUID
        Owner; the query and delete are scoped to it.
    category_id : UUID
        The category being deleted.

    Returns
    -------
    int
        The number of budgets deleted (0 or 1).
    """
    rows = session.scalars(
        select(CategoryBudgetRow).where(
            CategoryBudgetRow.user_id == user_id, CategoryBudgetRow.category_id == category_id
        )
    ).all()
    for row in rows:
        session.delete(row)
    return len(rows)
