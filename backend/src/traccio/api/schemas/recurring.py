"""Request and response schemas for the recurring-series endpoints (ADR 0040).

A *suggestion* is a detected series the user may confirm; nothing is written
until they act. Confirming persists a
:class:`~traccio.domain.recurring.RecurringSeries`; ignoring records a
dismissal. Every amount is a **positive** magnitude in minor units — these are
charges, and the screen shows what they cost — unlike ``TransactionResponse``,
whose outflows are negative.
"""

from datetime import date
from uuid import UUID

from pydantic import BaseModel, Field

from traccio.domain.enums import RecurringCadence, RecurringStatus
from traccio.domain.recurring import RecurringSeries
from traccio.services.recurring import RecurringSuggestion, SeriesSummary


class RecurringSuggestionResponse(BaseModel):
    """One detected series as returned to the client.

    Mirrors :class:`~traccio.services.recurring.RecurringSuggestion`.

    Attributes
    ----------
    series_key : str
        Normalized counterparty key; echo it back to confirm or ignore.
    currency : str
        ISO 4217 code of the charges.
    cadence : RecurringCadence
        Weekly, monthly or yearly.
    display_name : str
        Label to show.
    amount : int
        Latest charge, positive minor units.
    typical_amount : int
        Median charge, positive minor units; echo it back to confirm or ignore.
    monthly_amount : int
        ``amount`` expressed per month.
    occurrences : int
        How many transactions form the series.
    last_date : date
        Date of the latest charge.
    next_expected_date : date
        When the next charge is due.
    category_id : UUID or None
        The latest charge's effective category.
    transaction_ids : list[UUID]
        The charges forming the series, oldest first.
    """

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
    transaction_ids: list[UUID]

    @classmethod
    def from_domain(cls, suggestion: RecurringSuggestion) -> "RecurringSuggestionResponse":
        """Project a :class:`~traccio.services.recurring.RecurringSuggestion`.

        Parameters
        ----------
        suggestion : RecurringSuggestion
            The detected series.

        Returns
        -------
        RecurringSuggestionResponse
            The client-facing view of ``suggestion``.
        """
        return cls(
            series_key=suggestion.series_key,
            currency=suggestion.currency,
            cadence=suggestion.cadence,
            display_name=suggestion.display_name,
            amount=suggestion.amount,
            typical_amount=suggestion.typical_amount,
            monthly_amount=suggestion.monthly_amount,
            occurrences=suggestion.occurrences,
            last_date=suggestion.last_date,
            next_expected_date=suggestion.next_expected_date,
            category_id=suggestion.category_id,
            transaction_ids=list(suggestion.transaction_ids),
        )


class RecurringSuggestionsResponse(BaseModel):
    """Envelope for the recurring-suggestions list.

    Attributes
    ----------
    suggestions : list[RecurringSuggestionResponse]
        Detected series, most expensive per month first.
    """

    suggestions: list[RecurringSuggestionResponse]


class RecurringSeriesResponse(BaseModel):
    """One confirmed series with its state derived at read time.

    Attributes
    ----------
    id : UUID
        Stable identifier; ``DELETE /recurring/{id}`` removes it.
    display_name : str
        Label to show.
    cadence : RecurringCadence
        Weekly, monthly or yearly.
    currency : str
        ISO 4217 code of the charges.
    status : RecurringStatus
        ``active`` counts towards the total; ``stopped`` and ``not_found`` do
        not.
    amount : int or None
        Latest charge, positive minor units; ``None`` when ``not_found``.
    monthly_amount : int
        ``amount`` per month; ``0`` when ``not_found``.
    occurrences : int
        How many transactions currently match.
    last_date : date or None
        Date of the latest charge.
    next_expected_date : date or None
        When the next charge is due; set only while ``active``.
    category_id : UUID or None
        The latest charge's effective category.
    """

    id: UUID
    display_name: str
    cadence: RecurringCadence
    currency: str
    status: RecurringStatus
    amount: int | None
    monthly_amount: int
    occurrences: int
    last_date: date | None
    next_expected_date: date | None
    category_id: UUID | None

    @classmethod
    def from_domain(
        cls, series: RecurringSeries, summary: SeriesSummary
    ) -> "RecurringSeriesResponse":
        """Project a confirmed series and its read-time summary.

        Parameters
        ----------
        series : RecurringSeries
            The persisted series.
        summary : SeriesSummary
            Its state derived from the current transactions.

        Returns
        -------
        RecurringSeriesResponse
            The client-facing view.
        """
        return cls(
            id=series.id,
            display_name=series.display_name,
            cadence=series.cadence,
            currency=series.currency,
            status=summary.status,
            amount=summary.amount,
            monthly_amount=summary.monthly_amount,
            occurrences=summary.occurrences,
            last_date=summary.last_date,
            next_expected_date=summary.next_expected_date,
            category_id=summary.category_id,
        )


class RecurringOverviewResponse(BaseModel):
    """Everything the Ricorrenti card and screen need in one response.

    Attributes
    ----------
    series : list[RecurringSeriesResponse]
        Confirmed series: active ones first by monthly cost, then stopped,
        then not found.
    monthly_total : int
        Sum of ``monthly_amount`` over active series in ``currency``, positive
        minor units. Series in other currencies are listed but not summed.
    currency : str
        The base currency ``monthly_total`` is in.
    suggestion_count : int
        How many detected series await confirmation.
    """

    series: list[RecurringSeriesResponse]
    monthly_total: int
    currency: str
    suggestion_count: int


class RecurringSeriesRequest(BaseModel):
    """Body naming a detected series, to confirm or to ignore it.

    Echo the suggestion's own fields back.

    Attributes
    ----------
    series_key : str
        The suggestion's ``series_key``.
    currency : str
        The suggestion's ``currency``.
    typical_amount : int
        The suggestion's ``typical_amount`` (positive minor units).
    """

    series_key: str = Field(min_length=1, max_length=128)
    currency: str = Field(min_length=3, max_length=3)
    typical_amount: int = Field(gt=0)
