"""Recurring-series detection: suggest, never persist (ADR 0040).

Groups the user's outflows by normalized counterparty
(:func:`~traccio.domain.recurring.normalize_series_key`) and currency, splits
each group into amount clusters, and suggests every cluster whose dates fall on
a weekly, monthly or yearly rhythm and that is still running. Like transfer
detection, nothing here writes: a series exists as data only once the user
confirms a suggestion.

:func:`summarize_series` is the read side for a *confirmed* series: it
re-matches occurrences by key and anchor amount on every call, so a new charge
joins the series without any write, and a cancelled one shows up as stopped.

This module is pure (no I/O) and imports only ``domain``.
"""

from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from itertools import pairwise
from statistics import median_low
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from traccio.domain.categories import effective_category
from traccio.domain.enums import (
    RecurringCadence,
    RecurringStatus,
    TransactionRole,
    TransactionStatus,
)
from traccio.domain.models import Transaction
from traccio.domain.recurring import (
    CADENCE_BANDS,
    MIN_OCCURRENCES,
    SeriesIdentity,
    display_name_for,
    is_active,
    monthly_equivalent,
    next_expected_date,
    normalize_series_key,
)
from traccio.domain.transaction_time import effective_calendar_date

# Every occurrence of a suggested series is within this fraction of the
# cluster's median amount (ADR 0040 §4).
AMOUNT_TOLERANCE = Fraction(1, 10)
# A cluster, a confirmed series and a dismissal are "the same series" when
# their amounts are within this fraction of the stored anchor — looser than
# detection so a modest price increase keeps matching the confirmed series.
MATCH_TOLERANCE = Fraction(1, 4)
# Greedy clustering starts a new cluster once an amount exceeds the cluster's
# smallest by this ratio (the widest spread ±AMOUNT_TOLERANCE allows).
_CLUSTER_SPREAD = Fraction(6, 5)
# At least this share of the gaps must fall in the cadence band.
_IN_BAND_SHARE = Fraction(4, 5)


@dataclass(frozen=True, slots=True)
class _Occurrence:
    """One candidate outflow, pre-normalized."""

    day: date
    amount: int  # positive magnitude, minor units
    transaction: Transaction


class RecurringSuggestion(BaseModel):
    """A detected series the user may confirm or ignore.

    Not persisted and carries no id (``GET /recurring/suggestions`` recomputes
    from scratch on every call).

    Attributes
    ----------
    series_key : str
        Normalized counterparty key the occurrences share.
    currency : str
        ISO 4217 code of the occurrences.
    cadence : RecurringCadence
        The detected rhythm.
    display_name : str
        Label derived from the latest occurrence.
    amount : int
        Latest occurrence, positive minor units.
    typical_amount : int
        Median occurrence, positive minor units — the anchor stored on confirm.
    monthly_amount : int
        ``amount`` expressed per month.
    occurrences : int
        How many transactions form the series.
    last_date : date
        The latest occurrence's date.
    next_expected_date : date
        When the next one is due.
    category_id : UUID or None
        The latest occurrence's effective category.
    transaction_ids : tuple[UUID, ...]
        The occurrences, oldest first.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    series_key: str
    currency: str
    cadence: RecurringCadence
    display_name: str
    amount: int
    typical_amount: int
    monthly_amount: int
    occurrences: int
    last_date: date
    next_expected_date: date
    category_id: UUID | None
    transaction_ids: tuple[UUID, ...]


class SeriesSummary(BaseModel):
    """The derived state of a confirmed series at read time.

    Attributes
    ----------
    status : RecurringStatus
        Active, stopped, or no occurrence found.
    amount : int or None
        Latest occurrence, positive minor units; ``None`` if not found.
    monthly_amount : int
        ``amount`` per month; ``0`` when not found.
    occurrences : int
        How many transactions currently match.
    last_date : date or None
        The latest occurrence's date.
    next_expected_date : date or None
        When the next one is due; ``None`` unless active.
    category_id : UUID or None
        The latest occurrence's effective category.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: RecurringStatus
    amount: int | None
    monthly_amount: int
    occurrences: int
    last_date: date | None
    next_expected_date: date | None
    category_id: UUID | None


def _within(amount: int, anchor: int, tolerance: Fraction) -> bool:
    """Whether ``amount`` is within ``tolerance`` of ``anchor`` (both positive)."""
    return abs(amount - anchor) <= tolerance * anchor


def _grouped_occurrences(
    transactions: Sequence[Transaction],
) -> dict[tuple[str, str], list[_Occurrence]]:
    """Personal, non-rejected, dated outflows grouped by (series key, currency).

    Each group is sorted by (date, id) so every later step is independent of
    the input order.
    """
    groups: dict[tuple[str, str], list[_Occurrence]] = defaultdict(list)
    for transaction in transactions:
        if transaction.role is not TransactionRole.PERSONAL:
            continue
        if transaction.status is TransactionStatus.REJECTED:
            continue
        if transaction.money.amount >= 0:
            continue
        day = effective_calendar_date(transaction)
        key = normalize_series_key(transaction.description)
        if day is None or key is None:
            continue
        groups[(key, transaction.money.currency)].append(
            _Occurrence(day=day, amount=-transaction.money.amount, transaction=transaction)
        )
    for occurrences in groups.values():
        occurrences.sort(key=lambda o: (o.day, str(o.transaction.id)))
    return groups


def _amount_clusters(occurrences: Sequence[_Occurrence]) -> list[list[_Occurrence]]:
    """Split a group into clusters of similar amounts, each sorted by date.

    Greedy over amounts in ascending order; a cluster only survives if every
    member is within :data:`AMOUNT_TOLERANCE` of its median.
    """
    by_amount = sorted(occurrences, key=lambda o: (o.amount, o.day, str(o.transaction.id)))
    clusters: list[list[_Occurrence]] = []
    for occurrence in by_amount:
        if clusters and occurrence.amount <= _CLUSTER_SPREAD * clusters[-1][0].amount:
            clusters[-1].append(occurrence)
        else:
            clusters.append([occurrence])
    valid = []
    for cluster in clusters:
        typical = median_low(o.amount for o in cluster)
        if all(_within(o.amount, typical, AMOUNT_TOLERANCE) for o in cluster):
            valid.append(sorted(cluster, key=lambda o: (o.day, str(o.transaction.id))))
    return valid


def _cadence_of(occurrences: Sequence[_Occurrence]) -> RecurringCadence | None:
    """The cadence the (date-sorted) occurrences follow, if any."""
    gaps = [(b.day - a.day).days for a, b in pairwise(occurrences)]
    if not gaps:
        return None
    typical_gap = median_low(gaps)
    for cadence, (low, high) in CADENCE_BANDS.items():
        if not low <= typical_gap <= high:
            continue
        if len(occurrences) < MIN_OCCURRENCES[cadence]:
            return None
        in_band = sum(1 for gap in gaps if low <= gap <= high)
        return cadence if in_band >= _IN_BAND_SHARE * len(gaps) else None
    return None


def matches_any(
    key: str, currency: str, amount: int, identities: Collection[SeriesIdentity]
) -> bool:
    """Whether a cluster is already covered by a confirmed or dismissed series."""
    return any(
        identity.series_key == key
        and identity.currency == currency
        and _within(amount, identity.anchor_amount, MATCH_TOLERANCE)
        for identity in identities
    )


def detect_recurring(
    transactions: Sequence[Transaction],
    *,
    today: date,
    confirmed: Collection[SeriesIdentity] = (),
    dismissed: Collection[SeriesIdentity] = (),
) -> list[RecurringSuggestion]:
    """Suggest recurring series among ``transactions``.

    Only personal, non-rejected outflows are considered. A suggestion needs a
    cadence (weekly/monthly/yearly by the median gap, with at least 80% of
    gaps in band and a minimum occurrence count), amounts within
    :data:`AMOUNT_TOLERANCE` of their median, and a last occurrence recent
    enough to still be running. Clusters matching a confirmed or dismissed
    series are skipped. Deterministic regardless of input order.

    Parameters
    ----------
    transactions : Sequence[Transaction]
        The user's transactions (already floored at the tracking start).
    today : date
        Reference day for the "still running" check.
    confirmed : Collection[SeriesIdentity]
        Series the user already confirmed.
    dismissed : Collection[SeriesIdentity]
        Series the user asked not to see again.

    Returns
    -------
    list[RecurringSuggestion]
        Most expensive per month first, then by key.
    """
    suggestions: list[RecurringSuggestion] = []
    for (key, currency), occurrences in _grouped_occurrences(transactions).items():
        for cluster in _amount_clusters(occurrences):
            cadence = _cadence_of(cluster)
            if cadence is None:
                continue
            latest = cluster[-1]
            if not is_active(latest.day, cadence, today):
                continue
            typical = median_low(o.amount for o in cluster)
            if matches_any(key, currency, typical, confirmed) or matches_any(
                key, currency, typical, dismissed
            ):
                continue
            suggestions.append(
                RecurringSuggestion(
                    series_key=key,
                    currency=currency,
                    cadence=cadence,
                    display_name=display_name_for(latest.transaction.description, key),
                    amount=latest.amount,
                    typical_amount=typical,
                    monthly_amount=monthly_equivalent(latest.amount, cadence),
                    occurrences=len(cluster),
                    last_date=latest.day,
                    next_expected_date=next_expected_date(latest.day, cadence),
                    category_id=effective_category(latest.transaction),
                    transaction_ids=tuple(o.transaction.id for o in cluster),
                )
            )
    suggestions.sort(key=lambda s: (-s.monthly_amount, s.series_key, s.currency, s.typical_amount))
    return suggestions


def summarize_series(
    transactions: Sequence[Transaction],
    *,
    identity: SeriesIdentity,
    cadence: RecurringCadence,
    today: date,
) -> SeriesSummary:
    """Derive a confirmed series' current state from ``transactions``.

    Occurrences are the outflows with the series' key and currency whose
    amount is within :data:`MATCH_TOLERANCE` of the anchor. The cadence is the
    confirmed one, not re-detected, so an irregular month does not make the
    series disappear.

    Parameters
    ----------
    transactions : Sequence[Transaction]
        The user's transactions (already floored at the tracking start).
    identity : SeriesIdentity
        The confirmed series' key, currency and anchor amount.
    cadence : RecurringCadence
        The confirmed cadence.
    today : date
        Reference day for the active/stopped check.

    Returns
    -------
    SeriesSummary
        The series' status and latest figures.
    """
    group = _grouped_occurrences(transactions).get((identity.series_key, identity.currency), [])
    matching = [o for o in group if _within(o.amount, identity.anchor_amount, MATCH_TOLERANCE)]
    if not matching:
        return SeriesSummary(
            status=RecurringStatus.NOT_FOUND,
            amount=None,
            monthly_amount=0,
            occurrences=0,
            last_date=None,
            next_expected_date=None,
            category_id=None,
        )
    latest = matching[-1]
    active = is_active(latest.day, cadence, today)
    return SeriesSummary(
        status=RecurringStatus.ACTIVE if active else RecurringStatus.STOPPED,
        amount=latest.amount,
        monthly_amount=monthly_equivalent(latest.amount, cadence),
        occurrences=len(matching),
        last_date=latest.day,
        next_expected_date=next_expected_date(latest.day, cadence) if active else None,
        category_id=effective_category(latest.transaction),
    )
