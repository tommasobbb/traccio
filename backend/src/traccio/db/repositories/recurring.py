"""Recurring-series queries: confirmed series and dismissals (ADR 0040)."""

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from traccio.db.mappers import recurring_series_to_row, row_to_recurring_series
from traccio.db.models import RecurringDismissalRow, RecurringSeriesRow
from traccio.domain.recurring import RecurringSeries, SeriesIdentity


def create_recurring_series(session: Session, *, series: RecurringSeries) -> RecurringSeries:
    """Persist a series the user confirmed.

    The caller owns the transaction boundary and commits.

    Parameters
    ----------
    session : Session
        Active database session.
    series : RecurringSeries
        The domain series to store.

    Returns
    -------
    RecurringSeries
        The persisted series.
    """
    row = recurring_series_to_row(series)
    session.add(row)
    return row_to_recurring_series(row)


def list_recurring_series(session: Session, user_id: UUID) -> list[RecurringSeries]:
    """Return the user's confirmed series, oldest confirmation first.

    Parameters
    ----------
    session : Session
        Active database session.
    user_id : UUID
        Owner whose series to return; the query is scoped to it.

    Returns
    -------
    list[RecurringSeries]
        The confirmed series (empty if none).
    """
    rows = session.scalars(
        select(RecurringSeriesRow)
        .where(RecurringSeriesRow.user_id == user_id)
        .order_by(RecurringSeriesRow.created_at, RecurringSeriesRow.id)
    ).all()
    return [row_to_recurring_series(row) for row in rows]


def delete_recurring_series(session: Session, *, user_id: UUID, series_id: UUID) -> bool:
    """Delete one of the user's confirmed series.

    The caller owns the transaction boundary and commits.

    Parameters
    ----------
    session : Session
        Active database session.
    user_id : UUID
        Owner; a series of another user is treated as unknown.
    series_id : UUID
        The series to delete.

    Returns
    -------
    bool
        ``True`` if a row was deleted, ``False`` if unknown or not the user's.
    """
    row = session.scalars(
        select(RecurringSeriesRow).where(
            RecurringSeriesRow.user_id == user_id, RecurringSeriesRow.id == series_id
        )
    ).one_or_none()
    if row is None:
        return False
    session.delete(row)
    return True


def create_recurring_dismissal(
    session: Session, *, user_id: UUID, identity: SeriesIdentity, key_version: int
) -> None:
    """Record that the user does not want a detected series suggested (idempotent).

    A repeated dismissal of the same identity is a no-op, matching the unique
    constraint. The caller owns the transaction boundary and commits.

    Parameters
    ----------
    session : Session
        Active database session.
    user_id : UUID
        Owner recording the dismissal; the row is scoped to it.
    identity : SeriesIdentity
        Key, currency and anchor amount of the dismissed series.
    key_version : int
        Normalization version the key was produced under.
    """
    existing = session.scalars(
        select(RecurringDismissalRow.id).where(
            RecurringDismissalRow.user_id == user_id,
            RecurringDismissalRow.series_key == identity.series_key,
            RecurringDismissalRow.currency == identity.currency,
            RecurringDismissalRow.anchor_amount == identity.anchor_amount,
        )
    ).one_or_none()
    if existing is not None:
        return
    session.add(
        RecurringDismissalRow(
            id=uuid4(),
            user_id=user_id,
            series_key=identity.series_key,
            key_version=key_version,
            currency=identity.currency,
            anchor_amount=identity.anchor_amount,
            created_at=datetime.now(UTC),
        )
    )


def list_recurring_dismissals(
    session: Session, user_id: UUID, *, key_version: int
) -> Sequence[SeriesIdentity]:
    """Return the user's dismissed series produced under ``key_version``.

    Dismissals keyed under an older normalization cannot match today's keys,
    so they are left out rather than compared.

    Parameters
    ----------
    session : Session
        Active database session.
    user_id : UUID
        Owner whose dismissals to return; the query is scoped to it.
    key_version : int
        The current normalization version.

    Returns
    -------
    Sequence[SeriesIdentity]
        The dismissed identities (empty if none).
    """
    rows = session.execute(
        select(
            RecurringDismissalRow.series_key,
            RecurringDismissalRow.currency,
            RecurringDismissalRow.anchor_amount,
        ).where(
            RecurringDismissalRow.user_id == user_id,
            RecurringDismissalRow.key_version == key_version,
        )
    ).all()
    return [SeriesIdentity(key, currency, anchor) for key, currency, anchor in rows]
