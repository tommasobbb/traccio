"""Recurring-series endpoints: overview, suggest (read-only), confirm, ignore, remove.

Detection only *suggests* (``GET /recurring/suggestions``); a series is
persisted only when the user confirms it (ADR 0040). Confirmed series are
re-matched against the transactions on every read, so their figures and
active/stopped status never need a write.

- ``GET /recurring`` — confirmed series, the monthly fixed-cost total and how
  many suggestions are waiting: one call feeds the Panoramica card and the
  Ricorrenti screen.
- ``GET /recurring/suggestions`` — detected, not yet confirmed or ignored.
- ``POST /recurring/confirm`` / ``POST /recurring/reject`` — act on one.
- ``DELETE /recurring/{id}`` — stop tracking a confirmed series.

Data safety (``docs/engineering.md``): these handlers log only ids and
counts — never amounts, keys or descriptions.
"""

from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from traccio.api.deps import current_tracking_start, current_user_id
from traccio.api.schemas.recurring import (
    RecurringOverviewResponse,
    RecurringSeriesRequest,
    RecurringSeriesResponse,
    RecurringSuggestionResponse,
    RecurringSuggestionsResponse,
)
from traccio.core.config import get_settings
from traccio.core.logging import get_logger
from traccio.db.repositories import (
    create_recurring_dismissal,
    create_recurring_series,
    delete_recurring_series,
    list_all_transactions,
    list_recurring_dismissals,
    list_recurring_series,
)
from traccio.db.session import get_session
from traccio.domain.enums import RecurringStatus
from traccio.domain.models import Transaction
from traccio.domain.recurring import KEY_VERSION, RecurringSeries, SeriesIdentity
from traccio.services.recurring import (
    RecurringSuggestion,
    detect_recurring,
    matches_any,
    summarize_series,
)

logger = get_logger(__name__)

router = APIRouter()

_STATUS_ORDER = {
    RecurringStatus.ACTIVE: 0,
    RecurringStatus.STOPPED: 1,
    RecurringStatus.NOT_FOUND: 2,
}


def _today() -> date:
    """The reference day for active/stopped checks (UTC calendar day)."""
    return datetime.now(UTC).date()


def _identity(series: RecurringSeries) -> SeriesIdentity:
    """A confirmed series' identity."""
    return SeriesIdentity(series.series_key, series.currency, series.anchor_amount)


def _current_identities(series: Sequence[RecurringSeries]) -> list[SeriesIdentity]:
    """Identities of the series keyed under today's normalization.

    A series keyed under an older :data:`KEY_VERSION` cannot match a detected
    cluster, so it is left out rather than compared.
    """
    return [_identity(s) for s in series if s.key_version == KEY_VERSION]


def _suggestions(
    session: Session,
    user_id: UUID,
    transactions: Sequence[Transaction],
    confirmed: Sequence[RecurringSeries],
) -> list[RecurringSuggestion]:
    """Run detection, excluding confirmed and dismissed series."""
    return detect_recurring(
        transactions,
        today=_today(),
        confirmed=_current_identities(confirmed),
        dismissed=list_recurring_dismissals(session, user_id, key_version=KEY_VERSION),
    )


def _series_response(
    series: RecurringSeries, transactions: Sequence[Transaction]
) -> RecurringSeriesResponse:
    """Project a confirmed series with its state derived from ``transactions``."""
    # A key from an older normalization matches nothing today: not_found.
    pool = transactions if series.key_version == KEY_VERSION else ()
    summary = summarize_series(
        pool, identity=_identity(series), cadence=series.cadence, today=_today()
    )
    return RecurringSeriesResponse.from_domain(series, summary)


@router.get("/recurring", response_model=RecurringOverviewResponse)
def recurring_overview(
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[UUID, Depends(current_user_id)],
    tracking_start: Annotated[date | None, Depends(current_tracking_start)],
) -> RecurringOverviewResponse:
    """Confirmed series, the monthly fixed-cost total, and the suggestion count.

    Floored at the user's tracking start like every detection (ADR 0025).
    ``monthly_total`` sums only active series in the base currency.

    Parameters
    ----------
    session : Session
        Request-scoped database session.
    user_id : UUID
        The user whose series to read.
    tracking_start : date or None
        The user's tracking-start floor.

    Returns
    -------
    RecurringOverviewResponse
        The overview.
    """
    base_currency = get_settings().fx_base_currency
    transactions = list_all_transactions(session, user_id, since=tracking_start)
    confirmed = list_recurring_series(session, user_id)
    series = [_series_response(s, transactions) for s in confirmed]
    series.sort(key=lambda s: (_STATUS_ORDER[s.status], -s.monthly_amount, s.display_name))
    monthly_total = sum(
        s.monthly_amount
        for s in series
        if s.status is RecurringStatus.ACTIVE and s.currency == base_currency
    )
    suggestion_count = len(_suggestions(session, user_id, transactions, confirmed))
    logger.info("recurring.overview", series=len(series), suggestions=suggestion_count)
    return RecurringOverviewResponse(
        series=series,
        monthly_total=monthly_total,
        currency=base_currency,
        suggestion_count=suggestion_count,
    )


@router.get("/recurring/suggestions", response_model=RecurringSuggestionsResponse)
def recurring_suggestions(
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[UUID, Depends(current_user_id)],
    tracking_start: Annotated[date | None, Depends(current_tracking_start)],
) -> RecurringSuggestionsResponse:
    """Detected series not yet confirmed or ignored.

    Computed on demand and **read-only**.

    Parameters
    ----------
    session : Session
        Request-scoped database session.
    user_id : UUID
        The user whose transactions to search.
    tracking_start : date or None
        The user's tracking-start floor; detection ignores rows before it.

    Returns
    -------
    RecurringSuggestionsResponse
        The suggestions, most expensive per month first.
    """
    transactions = list_all_transactions(session, user_id, since=tracking_start)
    confirmed = list_recurring_series(session, user_id)
    suggestions = _suggestions(session, user_id, transactions, confirmed)
    logger.info("recurring.suggestions", count=len(suggestions))
    return RecurringSuggestionsResponse(
        suggestions=[RecurringSuggestionResponse.from_domain(s) for s in suggestions]
    )


@router.post(
    "/recurring/confirm",
    response_model=RecurringSeriesResponse,
    status_code=status.HTTP_201_CREATED,
)
def confirm_recurring(
    body: RecurringSeriesRequest,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[UUID, Depends(current_user_id)],
    tracking_start: Annotated[date | None, Depends(current_tracking_start)],
) -> RecurringSeriesResponse:
    """Confirm a detected series so it is tracked.

    Detection is re-run so the stored cadence, anchor and label come from the
    server, not the client: ``409 already_confirmed`` if a confirmed series
    already covers it, ``422 not_detected`` if it no longer qualifies (e.g. a
    stale screen).

    Parameters
    ----------
    body : RecurringSeriesRequest
        The suggestion's key, currency and typical amount.
    session : Session
        Request-scoped database session.
    user_id : UUID
        The user confirming.
    tracking_start : date or None
        The user's tracking-start floor.

    Returns
    -------
    RecurringSeriesResponse
        The new series with its current state.
    """
    transactions = list_all_transactions(session, user_id, since=tracking_start)
    confirmed = list_recurring_series(session, user_id)
    if matches_any(
        body.series_key, body.currency, body.typical_amount, _current_identities(confirmed)
    ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="already_confirmed")
    suggestion = next(
        (
            s
            for s in _suggestions(session, user_id, transactions, confirmed)
            if matches_any(
                s.series_key,
                s.currency,
                s.typical_amount,
                [SeriesIdentity(body.series_key, body.currency, body.typical_amount)],
            )
        ),
        None,
    )
    if suggestion is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="not_detected"
        )
    series = create_recurring_series(
        session,
        series=RecurringSeries(
            user_id=user_id,
            series_key=suggestion.series_key,
            key_version=KEY_VERSION,
            cadence=suggestion.cadence,
            currency=suggestion.currency,
            anchor_amount=suggestion.typical_amount,
            display_name=suggestion.display_name,
            created_at=datetime.now(UTC),
        ),
    )
    session.commit()
    logger.info("recurring.confirm", series_id=str(series.id))
    return _series_response(series, transactions)


@router.post("/recurring/reject", status_code=status.HTTP_204_NO_CONTENT)
def reject_recurring(
    body: RecurringSeriesRequest,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[UUID, Depends(current_user_id)],
) -> None:
    """Ignore a detected series so it is not suggested again. Idempotent.

    Parameters
    ----------
    body : RecurringSeriesRequest
        The suggestion's key, currency and typical amount.
    session : Session
        Request-scoped database session.
    user_id : UUID
        The user ignoring it.
    """
    create_recurring_dismissal(
        session,
        user_id=user_id,
        identity=SeriesIdentity(body.series_key, body.currency, body.typical_amount),
        key_version=KEY_VERSION,
    )
    session.commit()
    logger.info("recurring.reject")


@router.delete("/recurring/{series_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_recurring(
    series_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    user_id: Annotated[UUID, Depends(current_user_id)],
) -> None:
    """Stop tracking a confirmed series. ``404`` if unknown or not the caller's.

    Removing does not dismiss: if the charges continue, the series may be
    suggested again.

    Parameters
    ----------
    series_id : UUID
        The series to remove.
    session : Session
        Request-scoped database session.
    user_id : UUID
        The user the series belongs to.
    """
    if not delete_recurring_series(session, user_id=user_id, series_id=series_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="unknown series")
    session.commit()
    logger.info("recurring.delete", series_id=str(series_id))
