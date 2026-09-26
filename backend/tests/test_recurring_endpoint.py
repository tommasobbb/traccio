"""Tests for the ``/recurring`` endpoints.

The app is built via the factory with ``get_session`` overridden to an
in-memory SQLite engine, and the router's reference day pinned, so detection,
persistence and the response schemas are exercised end to end. Values are
synthetic (see ``docs/engineering.md``).
"""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from tests.conftest import sqlite_engine as _sqlite_engine
from traccio.api.main import create_app
from traccio.api.routers import recurring as recurring_router
from traccio.core.config import get_settings
from traccio.db.models import RecurringSeriesRow, TransactionRow
from traccio.db.repositories import set_tracking_start_date
from traccio.db.session import get_session
from traccio.domain.enums import KeyStrategy, RecurringCadence, TransactionRole, TransactionStatus

_TODAY = date(2026, 6, 20)
_STREAMING = "Test Streaming Srl"
_STREAMING_KEY = "test streaming srl"


@pytest.fixture(autouse=True)
def _pin_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(recurring_router, "_today", lambda: _TODAY)


def _tx(
    *,
    user_id: UUID,
    day: date,
    amount: int,
    description: str = _STREAMING,
    role: TransactionRole = TransactionRole.PERSONAL,
) -> TransactionRow:
    """Build a synthetic booked transaction row."""
    when = datetime(day.year, day.month, day.day, tzinfo=UTC)
    key = uuid4().hex
    return TransactionRow(
        id=uuid4(),
        user_id=user_id,
        account_id=uuid4(),
        amount=amount,
        currency="EUR",
        booked_at=when,
        value_date=when,
        description=description,
        display_description=None,
        status=TransactionStatus.BOOKED,
        role=role,
        entry_reference=key,
        stable_key=key,
        key_strategy=KeyStrategy.ENTRY_REFERENCE,
    )


def _monthly(
    user_id: UUID,
    amount: int,
    *,
    count: int = 3,
    last: date = date(2026, 6, 15),
    description: str = _STREAMING,
    role: TransactionRole = TransactionRole.PERSONAL,
) -> list[TransactionRow]:
    return [
        _tx(
            user_id=user_id,
            day=last - timedelta(days=30 * i),
            amount=amount,
            description=description,
            role=role,
        )
        for i in range(count)
    ]


def _seeded(*rows: TransactionRow) -> Engine:
    engine = _sqlite_engine()
    with Session(engine) as session:
        session.add_all(rows)
        session.commit()
    return engine


def _client(engine: Engine) -> TestClient:
    def override_get_session() -> Iterator[Session]:
        session = Session(engine)
        try:
            yield session
        finally:
            session.close()

    app = create_app()
    app.dependency_overrides[get_session] = override_get_session
    return TestClient(app)


def _body(typical_amount: int = 999) -> dict[str, object]:
    return {"series_key": _STREAMING_KEY, "currency": "EUR", "typical_amount": typical_amount}


def test_suggestions_list_a_monthly_series() -> None:
    user = get_settings().dev_user_id
    client = _client(_seeded(*_monthly(user, -999)))

    response = client.get("/recurring/suggestions")

    assert response.status_code == 200
    [suggestion] = response.json()["suggestions"]
    assert suggestion["series_key"] == _STREAMING_KEY
    assert suggestion["display_name"] == _STREAMING
    assert suggestion["cadence"] == "monthly"
    assert suggestion["amount"] == 999
    assert suggestion["monthly_amount"] == 999
    assert suggestion["next_expected_date"] == "2026-07-15"
    assert len(suggestion["transaction_ids"]) == 3


def test_other_users_and_transfers_are_not_seen() -> None:
    user = get_settings().dev_user_id
    client = _client(
        _seeded(
            *_monthly(uuid4(), -999),
            *_monthly(user, -500, description="Test Gym", role=TransactionRole.TRANSFER),
        )
    )
    assert client.get("/recurring/suggestions").json() == {"suggestions": []}


def test_detection_is_floored_at_tracking_start() -> None:
    user = get_settings().dev_user_id
    engine = _seeded(*_monthly(user, -999))
    with Session(engine) as session:
        set_tracking_start_date(session, user_id=user, value=date(2026, 5, 1))
        session.commit()

    # Only the two charges after the floor remain: not enough for monthly.
    assert _client(engine).get("/recurring/suggestions").json() == {"suggestions": []}


def test_confirm_then_overview() -> None:
    user = get_settings().dev_user_id
    client = _client(
        _seeded(*_monthly(user, -999), *_monthly(user, -500, count=4, description="Test Gym"))
    )

    confirmed = client.post("/recurring/confirm", json=_body())

    assert confirmed.status_code == 201
    series = confirmed.json()
    assert series["display_name"] == _STREAMING
    assert series["status"] == "active"
    assert series["amount"] == 999
    overview = client.get("/recurring").json()
    assert overview["monthly_total"] == 999
    assert overview["currency"] == "EUR"
    assert overview["suggestion_count"] == 1  # the gym, still unconfirmed
    assert [s["id"] for s in overview["series"]] == [series["id"]]
    [left] = client.get("/recurring/suggestions").json()["suggestions"]
    assert left["series_key"] == "test gym"


def test_confirm_twice_conflicts() -> None:
    user = get_settings().dev_user_id
    client = _client(_seeded(*_monthly(user, -999)))

    assert client.post("/recurring/confirm", json=_body()).status_code == 201
    response = client.post("/recurring/confirm", json=_body())

    assert response.status_code == 409
    assert response.json()["detail"] == "already_confirmed"


def test_confirm_an_undetected_series_is_rejected() -> None:
    user = get_settings().dev_user_id
    client = _client(_seeded(*_monthly(user, -999, count=2)))

    response = client.post("/recurring/confirm", json=_body())

    assert response.status_code == 422
    assert response.json()["detail"] == "not_detected"


def test_reject_hides_the_suggestion_idempotently() -> None:
    user = get_settings().dev_user_id
    client = _client(_seeded(*_monthly(user, -999)))

    assert client.post("/recurring/reject", json=_body()).status_code == 204
    assert client.post("/recurring/reject", json=_body()).status_code == 204

    assert client.get("/recurring/suggestions").json() == {"suggestions": []}
    assert client.get("/recurring").json()["suggestion_count"] == 0


def test_stopped_and_other_currency_series_are_not_totalled() -> None:
    user = get_settings().dev_user_id
    engine = _seeded(*_monthly(user, -999, last=date(2026, 3, 1)))
    with Session(engine) as session:
        for key, currency in ((_STREAMING_KEY, "EUR"), ("test cloud", "USD")):
            session.add(
                RecurringSeriesRow(
                    id=uuid4(),
                    user_id=user,
                    series_key=key,
                    key_version=1,
                    cadence=RecurringCadence.MONTHLY,
                    currency=currency,
                    anchor_amount=999,
                    display_name=key,
                    created_at=datetime(2026, 6, 1, tzinfo=UTC),
                )
            )
        session.commit()

    overview = _client(engine).get("/recurring").json()

    assert overview["monthly_total"] == 0
    assert [s["status"] for s in overview["series"]] == ["stopped", "not_found"]


def test_delete_series() -> None:
    user = get_settings().dev_user_id
    client = _client(_seeded(*_monthly(user, -999)))
    series_id = client.post("/recurring/confirm", json=_body()).json()["id"]

    assert client.delete(f"/recurring/{series_id}").status_code == 204
    assert client.delete(f"/recurring/{series_id}").status_code == 404
    assert client.get("/recurring").json()["series"] == []
    # Removing does not dismiss: the series is suggested again.
    assert len(client.get("/recurring/suggestions").json()["suggestions"]) == 1
