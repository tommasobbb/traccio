"""category_budgets.

Adds the monthly per-category spending cap (ADR 0041):

- ``category_budgets`` — one row per budgeted category, unique on
  ``(user_id, category_id)``. Carries only the cap; progress ("spent") is
  derived on every read from the same category partition as the dashboard,
  never stored. Removed explicitly when its category is deleted (no DB
  cascade), same as the category's rules.

Portable across SQLite (local checks) and PostgreSQL.

Revision ID: c2d4e6f8a0b1
Revises: b1c3d5e7f9a2
Create Date: 2026-09-26 23:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c2d4e6f8a0b1"
down_revision: str | Sequence[str] | None = "b1c3d5e7f9a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "category_budgets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_category_budgets_category_id_categories"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_category_budgets_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_category_budgets")),
        sa.UniqueConstraint("user_id", "category_id", name=op.f("uq_category_budgets_user_id")),
    )
    op.create_index(
        op.f("ix_category_budgets_user_id"), "category_budgets", ["user_id"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_category_budgets_user_id"), table_name="category_budgets")
    op.drop_table("category_budgets")
