"""Persisted :class:`~traccio.domain.recurring.RecurringSeries` and its dismissals.

Neither table references ``transactions``: a series is identified by its
normalized key, currency and anchor amount and re-matched on every read (ADR
0040 §1), so purging a connection or deleting a manual transaction never has
to touch them.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from traccio.db.base import Base
from traccio.db.models._common import _enum_column
from traccio.domain.enums import RecurringCadence

# Normalized keys are capped at a handful of tokens; 128 leaves ample room.
_SERIES_KEY_LENGTH = 128


class RecurringSeriesRow(Base):
    """Persisted :class:`~traccio.domain.recurring.RecurringSeries`.

    Created only when the user confirms a suggestion. Unique on
    ``(user_id, series_key, currency, anchor_amount)``.

    Attributes
    ----------
    id : UUID
        Primary key.
    user_id : UUID
        Owning user (foreign key, indexed).
    series_key : str
        Normalized counterparty key.
    key_version : int
        Normalization version the key was produced under.
    cadence : RecurringCadence
        Weekly, monthly or yearly.
    currency : str
        ISO 4217 code of the charges.
    anchor_amount : int
        Typical charge at confirmation, positive minor units.
    display_name : str
        Label shown to the user.
    created_at : datetime
        Confirmation timestamp (timezone-aware, UTC).
    """

    __tablename__ = "recurring_series"
    __table_args__ = (UniqueConstraint("user_id", "series_key", "currency", "anchor_amount"),)

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("users.id"), index=True)
    series_key: Mapped[str] = mapped_column(String(_SERIES_KEY_LENGTH))
    key_version: Mapped[int] = mapped_column(Integer())
    cadence: Mapped[RecurringCadence] = mapped_column(_enum_column(RecurringCadence))
    currency: Mapped[str] = mapped_column(String(3))
    anchor_amount: Mapped[int] = mapped_column(BigInteger())
    display_name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RecurringDismissalRow(Base):
    """A detected series the user asked not to see again.

    Purely a suppression marker, matched like a confirmed series (same key and
    currency, amount near the anchor). Unique on ``(user_id, series_key,
    currency, anchor_amount)`` so repeated dismissals are idempotent.

    Attributes
    ----------
    id : UUID
        Primary key.
    user_id : UUID
        Owning user (foreign key, indexed).
    series_key : str
        Normalized counterparty key.
    key_version : int
        Normalization version the key was produced under.
    currency : str
        ISO 4217 code.
    anchor_amount : int
        Typical charge when dismissed, positive minor units.
    created_at : datetime
        Dismissal timestamp (timezone-aware, UTC).
    """

    __tablename__ = "recurring_dismissals"
    __table_args__ = (UniqueConstraint("user_id", "series_key", "currency", "anchor_amount"),)

    id: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(Uuid(), ForeignKey("users.id"), index=True)
    series_key: Mapped[str] = mapped_column(String(_SERIES_KEY_LENGTH))
    key_version: Mapped[int] = mapped_column(Integer())
    currency: Mapped[str] = mapped_column(String(3))
    anchor_amount: Mapped[int] = mapped_column(BigInteger())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
