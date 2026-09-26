"""Persisted :class:`~traccio.domain.budgets.CategoryBudget` (ADR 0041)."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from traccio.db.base import Base


class CategoryBudgetRow(Base):
    """Persisted :class:`~traccio.domain.budgets.CategoryBudget`.

    Unique on ``(user_id, category_id)``: one budget per category. Removed
    explicitly by :func:`~traccio.db.repositories.delete_category`, not by a DB
    cascade, same as the category's rules.

    Attributes
    ----------
    id : UUID
        Primary key.
    user_id : UUID
        Owning user (foreign key, indexed).
    category_id : UUID
        The budgeted category (foreign key).
    amount : int
        The monthly cap, positive minor units.
    currency : str
        ISO 4217 code of ``amount``.
    created_at : datetime
        When it was set (timezone-aware, UTC).
    updated_at : datetime
        When ``amount`` last changed (timezone-aware, UTC).
    """

    __tablename__ = "category_budgets"
    __table_args__ = (UniqueConstraint("user_id", "category_id"),)

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("users.id"), index=True)
    category_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("categories.id"))
    amount: Mapped[int] = mapped_column(BigInteger())
    currency: Mapped[str] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
