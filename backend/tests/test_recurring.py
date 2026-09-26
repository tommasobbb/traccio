"""Tests for recurring-series detection (``domain/recurring`` and ``services/recurring``).

Pure unit tests: no database, no network. Descriptions are synthetic imitations
of bank formats with invented names and references (see
``docs/engineering.md``).
"""

import random
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from traccio.domain import KeyStrategy, Money, Transaction, TransactionRole, TransactionStatus
from traccio.domain.enums import RecurringCadence, RecurringStatus
from traccio.domain.recurring import (
    SeriesIdentity,
    display_name_for,
    is_active,
    monthly_equivalent,
    next_expected_date,
    normalize_series_key,
)
from traccio.services.recurring import detect_recurring, summarize_series

_TODAY = date(2026, 6, 20)


def _tx(
    day: date,
    amount: int,
    *,
    description: str = "Test Streaming Srl",
    currency: str = "EUR",
    role: TransactionRole = TransactionRole.PERSONAL,
    status: TransactionStatus = TransactionStatus.BOOKED,
) -> Transaction:
    """Build a synthetic transaction booked on ``day``."""
    return Transaction(
        id=uuid4(),
        user_id=uuid4(),
        account_id=uuid4(),
        money=Money(amount=amount, currency=currency),
        booked_at=datetime(day.year, day.month, day.day, tzinfo=UTC),
        description=description,
        status=status,
        role=role,
        stable_key=uuid4().hex,
        key_strategy=KeyStrategy.ENTRY_REFERENCE,
    )


def _monthly(
    amounts: list[int],
    *,
    last: date = date(2026, 6, 15),
    description: str = "Test Streaming Srl",
    currency: str = "EUR",
    role: TransactionRole = TransactionRole.PERSONAL,
    status: TransactionStatus = TransactionStatus.BOOKED,
) -> list[Transaction]:
    """One charge every 30 days ending on ``last``, oldest first."""
    days = [last - timedelta(days=30 * i) for i in reversed(range(len(amounts)))]
    return [
        _tx(day, amount, description=description, currency=currency, role=role, status=status)
        for day, amount in zip(days, amounts, strict=True)
    ]


# --- normalization -------------------------------------------------------------


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("Test Streaming Srl", "test streaming srl"),
        ("Carrefour 3578", "carrefour"),
        (
            "PAGAMENTO ADUE COD. DISP.: 1234567890 NOME: TESTFONE MANDATO: FM-000-1 PFM:CAU:<>",
            "testfone",
        ),
        (
            "PAGAMENTO POS EFFETTUATO IL 26/05/2026 ALLE ORE 11:27 MEDIANTE LA CARTA "
            "1234 XXXX XXXX XX56 PRESSO TESTPADEL.IO",
            "testpadel io",
        ),
        ("1234567890/PAYPAL PayPal Europe S.a.r.l.", "paypal europe"),
        ("Sumup *test Shop", "sumup test shop"),
        ("ADDEBITO SDD Test Energia", "test energia"),
        ("123456 / 7890", None),
        ("   ", None),
    ],
)
def test_normalize_series_key(description: str, expected: str | None) -> None:
    assert normalize_series_key(description) == expected


def test_normalize_drops_varying_references() -> None:
    a = "NOME: TESTFONE MANDATO: FM-111"
    b = "NOME: TESTFONE MANDATO: FM-222"
    assert normalize_series_key(a) == normalize_series_key(b)


def test_display_name_prefers_key_for_structured_strings() -> None:
    assert display_name_for("PAGAMENTO ADUE NOME: TESTFONE MANDATO: X", "testfone") == "Testfone"
    assert display_name_for("1234567890/PAYPAL PayPal", "paypal") == "Paypal"
    assert display_name_for(" Test Streaming Srl ", "test streaming srl") == "Test Streaming Srl"


# --- cadence helpers -----------------------------------------------------------


def test_monthly_equivalent() -> None:
    assert monthly_equivalent(1000, RecurringCadence.MONTHLY) == 1000
    assert monthly_equivalent(1200, RecurringCadence.YEARLY) == 100
    assert monthly_equivalent(300, RecurringCadence.WEEKLY) == 1300
    # 18 / 12 = 1.5 rounds half to even.
    assert monthly_equivalent(18, RecurringCadence.YEARLY) == 2


def test_next_expected_date_clamps_to_month_end() -> None:
    assert next_expected_date(date(2026, 1, 31), RecurringCadence.MONTHLY) == date(2026, 2, 28)
    assert next_expected_date(date(2026, 12, 15), RecurringCadence.MONTHLY) == date(2027, 1, 15)
    assert next_expected_date(date(2024, 2, 29), RecurringCadence.YEARLY) == date(2025, 2, 28)
    assert next_expected_date(date(2026, 6, 1), RecurringCadence.WEEKLY) == date(2026, 6, 8)


def test_is_active_allows_one_and_a_half_periods() -> None:
    assert is_active(_TODAY - timedelta(days=45), RecurringCadence.MONTHLY, _TODAY)
    assert not is_active(_TODAY - timedelta(days=46), RecurringCadence.MONTHLY, _TODAY)


# --- detection -----------------------------------------------------------------


def test_detects_a_monthly_series() -> None:
    txs = _monthly([-999, -999, -999])

    [suggestion] = detect_recurring(txs, today=_TODAY)

    assert suggestion.cadence is RecurringCadence.MONTHLY
    assert suggestion.series_key == "test streaming srl"
    assert suggestion.amount == 999
    assert suggestion.typical_amount == 999
    assert suggestion.monthly_amount == 999
    assert suggestion.occurrences == 3
    assert suggestion.last_date == date(2026, 6, 15)
    assert suggestion.next_expected_date == date(2026, 7, 15)
    assert suggestion.transaction_ids == tuple(t.id for t in txs)


def test_two_monthly_charges_are_not_enough() -> None:
    assert detect_recurring(_monthly([-999, -999]), today=_TODAY) == []


def test_detects_a_yearly_series_from_two_charges() -> None:
    txs = [_tx(date(2025, 5, 10), -12000), _tx(date(2026, 5, 12), -12000)]

    [suggestion] = detect_recurring(txs, today=_TODAY)

    assert suggestion.cadence is RecurringCadence.YEARLY
    assert suggestion.monthly_amount == 1000


def test_detects_a_weekly_series() -> None:
    days = [date(2026, 6, 18) - timedelta(days=7 * i) for i in range(4)]
    [suggestion] = detect_recurring([_tx(d, -500) for d in days], today=_TODAY)
    assert suggestion.cadence is RecurringCadence.WEEKLY


def test_amounts_beyond_ten_percent_split_the_series() -> None:
    # 1000 / 1300 alternate: neither cluster has three monthly charges.
    assert detect_recurring(_monthly([-1000, -1300, -1000, -1300]), today=_TODAY) == []


def test_amounts_within_ten_percent_stay_one_series() -> None:
    [suggestion] = detect_recurring(_monthly([-1000, -1050, -980]), today=_TODAY)
    assert suggestion.amount == 980
    assert suggestion.typical_amount == 1000


def test_one_payee_with_two_plans_yields_two_series() -> None:
    txs = _monthly([-799, -799, -799], description="NOME: TESTFONE MANDATO: A") + _monthly(
        [-499, -499, -499], last=date(2026, 6, 10), description="NOME: TESTFONE MANDATO: B"
    )

    suggestions = detect_recurring(txs, today=_TODAY)

    assert [s.typical_amount for s in suggestions] == [799, 499]


def test_irregular_dates_are_not_a_series() -> None:
    days = [date(2026, 3, 1), date(2026, 3, 12), date(2026, 4, 20), date(2026, 6, 1)]
    assert detect_recurring([_tx(d, -3650) for d in days], today=_TODAY) == []


def test_a_series_that_stopped_is_not_suggested() -> None:
    assert detect_recurring(_monthly([-999] * 3, last=date(2026, 4, 1)), today=_TODAY) == []


@pytest.mark.parametrize("role", [TransactionRole.TRANSFER, TransactionRole.ADVANCE])
def test_only_personal_outflows_count(role: TransactionRole) -> None:
    assert detect_recurring(_monthly([-999] * 3, role=role), today=_TODAY) == []


def test_rejected_charges_do_not_count() -> None:
    txs = _monthly([-999] * 3, status=TransactionStatus.REJECTED)
    assert detect_recurring(txs, today=_TODAY) == []


def test_income_is_ignored() -> None:
    assert detect_recurring(_monthly([150000] * 3), today=_TODAY) == []


def test_currencies_are_separate_series() -> None:
    txs = _monthly([-999] * 2) + _monthly([-999], last=date(2026, 7, 15), currency="USD")
    assert detect_recurring(txs, today=_TODAY) == []


def test_confirmed_and_dismissed_series_are_skipped() -> None:
    txs = _monthly([-999] * 3)
    identity = SeriesIdentity("test streaming srl", "EUR", 1100)  # within 25%

    assert detect_recurring(txs, today=_TODAY, confirmed=[identity]) == []
    assert detect_recurring(txs, today=_TODAY, dismissed=[identity]) == []
    far = SeriesIdentity("test streaming srl", "EUR", 2000)
    assert len(detect_recurring(txs, today=_TODAY, dismissed=[far])) == 1


def test_detection_is_independent_of_input_order() -> None:
    txs = (
        _monthly([-999] * 3)
        + _monthly([-500] * 4, description="Test Gym")
        + _monthly([-12] * 3, description="Test Cloud")
    )
    expected = detect_recurring(txs, today=_TODAY)
    shuffled = txs[:]
    random.Random(7).shuffle(shuffled)

    assert detect_recurring(shuffled, today=_TODAY) == expected
    assert [s.monthly_amount for s in expected] == [999, 500, 12]


# --- confirmed-series summary ---------------------------------------------------


def test_summary_of_an_active_series_uses_the_latest_charge() -> None:
    txs = _monthly([-999, -999, -1199])  # a price increase within the match window

    summary = summarize_series(
        txs,
        identity=SeriesIdentity("test streaming srl", "EUR", 999),
        cadence=RecurringCadence.MONTHLY,
        today=_TODAY,
    )

    assert summary.status is RecurringStatus.ACTIVE
    assert summary.amount == 1199
    assert summary.monthly_amount == 1199
    assert summary.occurrences == 3
    assert summary.next_expected_date == date(2026, 7, 15)


def test_summary_of_a_stopped_series() -> None:
    summary = summarize_series(
        _monthly([-999] * 3, last=date(2026, 3, 1)),
        identity=SeriesIdentity("test streaming srl", "EUR", 999),
        cadence=RecurringCadence.MONTHLY,
        today=_TODAY,
    )
    assert summary.status is RecurringStatus.STOPPED
    assert summary.next_expected_date is None


def test_summary_when_nothing_matches() -> None:
    summary = summarize_series(
        _monthly([-999] * 3),
        identity=SeriesIdentity("other payee", "EUR", 999),
        cadence=RecurringCadence.MONTHLY,
        today=_TODAY,
    )
    assert summary.status is RecurringStatus.NOT_FOUND
    assert summary.amount is None
    assert summary.monthly_amount == 0
