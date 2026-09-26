"""Recurring series: the pure vocabulary behind "Ricorrenti" (ADR 0040).

A *recurring series* is a run of outflows to the same counterparty, for about
the same amount, on a regular cadence — a phone plan, a streaming
subscription, a gym. No bank marks a payment as recurring, so it is detected
(``services/recurring.py``) and only ever *suggested*; a series exists as data
only once the user confirms it.

There is no counterparty column (``description`` is remittance text or the
counterparty name, whichever the bank sent), so a series is identified by a
**normalized description** — the *series key* — rather than by transaction
ids. :func:`normalize_series_key` is that normalization; bumping
:data:`KEY_VERSION` whenever its output changes lets stored series keyed by an
older version be recognised instead of silently matching nothing.

This module is pure (no I/O) and imports nothing outside ``domain/``.
"""

import calendar
import re
from datetime import date, datetime, timedelta
from fractions import Fraction
from typing import NamedTuple
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from traccio.domain.enums import RecurringCadence

# Bump whenever normalize_series_key's output changes for any input, so series
# stored under an older normalization are detectable (ADR 0040 §1).
KEY_VERSION = 1

# Nominal length of one period, used for "is it still active?" and for the
# acceptance band of the gap between two occurrences.
_PERIOD_DAYS: dict[RecurringCadence, int] = {
    RecurringCadence.WEEKLY: 7,
    RecurringCadence.MONTHLY: 30,
    RecurringCadence.YEARLY: 365,
}

# Inclusive day bands a gap between two consecutive occurrences must fall in.
# Wide enough for weekend/holiday booking shifts and 28-31-day months.
CADENCE_BANDS: dict[RecurringCadence, tuple[int, int]] = {
    RecurringCadence.WEEKLY: (6, 8),
    RecurringCadence.MONTHLY: (25, 35),
    RecurringCadence.YEARLY: (350, 380),
}

# Fewest occurrences before a cadence is believable: two yearly charges are
# already a year of evidence, two monthly ones could be chance.
MIN_OCCURRENCES: dict[RecurringCadence, int] = {
    RecurringCadence.WEEKLY: 4,
    RecurringCadence.MONTHLY: 3,
    RecurringCadence.YEARLY: 2,
}

# A series whose last occurrence is older than this many periods is stopped.
_ACTIVE_PERIODS = Fraction(3, 2)

# Structured Italian bank strings carry the counterparty in a labelled field.
# SEPA direct debit: "... NOME: ILIAD MANDATO: FM-... PFM:CAU:<>".
_NAME_FIELD = re.compile(r"\bNOME:\s*(.+?)(?=\s+[A-Z]{2,}:|$)")
# Card payment: "PAGAMENTO POS EFFETTUATO IL ... MEDIANTE LA CARTA ... PRESSO X".
_MERCHANT_FIELD = re.compile(r"\bPRESSO\s+(.+)$")
# Leading boilerplate that says how, not whom, when no field above matched.
_NOISE_PREFIXES = (
    "pagamento pos ",
    "pagamento adue ",
    "addebito sdd ",
    "addebito diretto ",
    "addebito ",
)
_NON_WORD = re.compile(r"[\W_]+")
# A long digit run means the raw text is mostly a reference, not a name.
_REFERENCE_RUN = re.compile(r"\d{6,}")
# Keep keys short and stable: trailing text is where references live.
_MAX_KEY_TOKENS = 6


def _counterparty_field(description: str) -> str | None:
    """The labelled counterparty inside a structured bank string, if any."""
    for pattern in (_NAME_FIELD, _MERCHANT_FIELD):
        match = pattern.search(description)
        if match is not None and match.group(1).strip():
            return match.group(1)
    return None


def normalize_series_key(description: str) -> str | None:
    """Reduce a raw bank description to a stable counterparty key.

    Casefolds, prefers a labelled counterparty field (``NOME:``, ``PRESSO``)
    when the bank sent a structured string, strips payment-method
    boilerplate, and drops every token that carries a digit (dates, times,
    card masks, mandate and transfer references, store numbers) or is a
    single character. Two charges from the same payee thus share a key even
    when each carries a different date or reference.

    Parameters
    ----------
    description : str
        The raw ``Transaction.description``.

    Returns
    -------
    str or None
        The key, or ``None`` if nothing identifying is left (e.g. a
        description made only of references).
    """
    text = _counterparty_field(description) or description
    text = text.casefold()
    for prefix in _NOISE_PREFIXES:
        if text.startswith(prefix):
            text = text[len(prefix) :]
            break
    tokens = [
        token
        for token in _NON_WORD.sub(" ", text).split()
        if len(token) > 1 and not any(ch.isdigit() for ch in token) and set(token) != {"x"}
    ]
    # "1234/PAYPAL PayPal Europe" repeats the name once the reference is gone.
    deduped = [token for i, token in enumerate(tokens) if i == 0 or token != tokens[i - 1]]
    if not deduped:
        return None
    return " ".join(deduped[:_MAX_KEY_TOKENS])


def display_name_for(description: str, series_key: str) -> str:
    """A human label for a series, from its latest raw description.

    A structured bank string (``NOME:`` / ``PRESSO``) or one carrying a long
    reference number is replaced by its title-cased key, since the raw text is
    mostly references; anything else is shown verbatim, trimmed.

    Parameters
    ----------
    description : str
        The latest occurrence's raw description.
    series_key : str
        Its normalized key.

    Returns
    -------
    str
        The label to show.
    """
    if _counterparty_field(description) is not None or _REFERENCE_RUN.search(description):
        return series_key.title()
    return description.strip() or series_key.title()


def period_days(cadence: RecurringCadence) -> int:
    """Nominal days in one period of ``cadence``."""
    return _PERIOD_DAYS[cadence]


def is_active(last_date: date, cadence: RecurringCadence, today: date) -> bool:
    """Whether a series last seen on ``last_date`` still counts as running.

    Parameters
    ----------
    last_date : date
        The most recent occurrence.
    cadence : RecurringCadence
        The series' cadence.
    today : date
        The reference day (passed in so the function stays pure).

    Returns
    -------
    bool
        ``True`` if no more than 1.5 periods have passed since ``last_date``.
    """
    return (today - last_date).days <= _ACTIVE_PERIODS * _PERIOD_DAYS[cadence]


def _add_months(day: date, months: int) -> date:
    """``day`` shifted by ``months`` calendar months, clamped to month end."""
    month_index = day.month - 1 + months
    year, month = day.year + month_index // 12, month_index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def next_expected_date(last_date: date, cadence: RecurringCadence) -> date:
    """When the occurrence after ``last_date`` is due.

    Calendar-aware: a charge on the 31st is next due on the last day of a
    shorter month.

    Parameters
    ----------
    last_date : date
        The most recent occurrence.
    cadence : RecurringCadence
        The series' cadence.

    Returns
    -------
    date
        The expected next date.
    """
    if cadence is RecurringCadence.WEEKLY:
        return last_date + timedelta(days=7)
    if cadence is RecurringCadence.MONTHLY:
        return _add_months(last_date, 1)
    return _add_months(last_date, 12)


def monthly_equivalent(amount: int, cadence: RecurringCadence) -> int:
    """What a charge of ``amount`` costs per month at ``cadence``.

    Weekly is ``amount * 52 / 12``, yearly ``amount / 12``, both rounded
    half-to-even to whole minor units.

    Parameters
    ----------
    amount : int
        One occurrence, in minor units.
    cadence : RecurringCadence
        How often it repeats.

    Returns
    -------
    int
        The monthly cost in minor units.
    """
    if cadence is RecurringCadence.WEEKLY:
        return round(Fraction(amount * 52, 12))
    if cadence is RecurringCadence.YEARLY:
        return round(Fraction(amount, 12))
    return amount


class SeriesIdentity(NamedTuple):
    """What identifies a series across reads: key, currency, anchor amount.

    Shared by confirmed series and dismissals (ADR 0040 §1).
    """

    series_key: str
    currency: str
    anchor_amount: int


class RecurringSeries(BaseModel):
    """A recurring series the user confirmed.

    Identified by ``(series_key, currency, anchor_amount)`` rather than by
    transaction ids (ADR 0040 §1): its occurrences are re-matched on every
    read, so new charges join it without any write. ``anchor_amount`` tells
    apart two series with the same payee (two phone lines on one operator).

    Attributes
    ----------
    id : UUID
        Primary key.
    user_id : UUID
        Owning user.
    series_key : str
        The :func:`normalize_series_key` output it matches.
    key_version : int
        The :data:`KEY_VERSION` the key was produced under.
    cadence : RecurringCadence
        How often it repeats.
    currency : str
        ISO 4217 code of its charges.
    anchor_amount : int
        Typical charge at confirmation, positive minor units. Occurrences
        match within a tolerance of it.
    display_name : str
        Label shown to the user.
    created_at : datetime
        When it was confirmed (UTC).
    """

    model_config = ConfigDict(extra="forbid")

    id: UUID = Field(default_factory=uuid4)
    user_id: UUID
    series_key: str
    key_version: int
    cadence: RecurringCadence
    currency: str
    anchor_amount: int
    display_name: str
    created_at: datetime
