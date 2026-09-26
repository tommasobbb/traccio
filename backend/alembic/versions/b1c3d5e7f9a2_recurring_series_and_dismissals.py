"""recurring_series and recurring_dismissals.

Adds the write side of recurring-series detection (ADR 0040):

- ``recurring_series`` — a series the user confirmed. Identified by
  ``(series_key, currency, anchor_amount)`` and re-matched against transactions
  on every read, so it carries no foreign key into ``transactions``.
- ``recurring_dismissals`` — a detected series the user asked not to see again,
  keyed the same way.

Both carry ``user_id`` (every query is scoped by it) and ``key_version``, the
normalization version their key was produced under. Portable across SQLite
(local checks) and PostgreSQL.

Revision ID: b1c3d5e7f9a2
Revises: a4b6c8d0e2f4
Create Date: 2026-09-26 22:45:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b1c3d5e7f9a2"
down_revision: str | Sequence[str] | None = "a4b6c8d0e2f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "recurring_series",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("series_key", sa.String(length=128), nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False),
        sa.Column(
            "cadence",
            sa.Enum("weekly", "monthly", "yearly", name="recurringcadence", native_enum=False),
            nullable=False,
        ),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("anchor_amount", sa.BigInteger(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_recurring_series_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recurring_series")),
        sa.UniqueConstraint(
            "user_id",
            "series_key",
            "currency",
            "anchor_amount",
            name=op.f("uq_recurring_series_user_id"),
        ),
    )
    op.create_index(
        op.f("ix_recurring_series_user_id"), "recurring_series", ["user_id"], unique=False
    )
    op.create_table(
        "recurring_dismissals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("series_key", sa.String(length=128), nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("anchor_amount", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_recurring_dismissals_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recurring_dismissals")),
        sa.UniqueConstraint(
            "user_id",
            "series_key",
            "currency",
            "anchor_amount",
            name=op.f("uq_recurring_dismissals_user_id"),
        ),
    )
    op.create_index(
        op.f("ix_recurring_dismissals_user_id"), "recurring_dismissals", ["user_id"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_recurring_dismissals_user_id"), table_name="recurring_dismissals")
    op.drop_table("recurring_dismissals")
    op.drop_index(op.f("ix_recurring_series_user_id"), table_name="recurring_series")
    op.drop_table("recurring_series")
