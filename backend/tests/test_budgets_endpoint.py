"""Tests for the ``/budgets`` endpoints.

The app is built via the factory with ``get_session`` overridden to an
in-memory SQLite engine, so persistence, the spending pipeline shared with the
dashboard, and the response schemas are exercised end to end. Values are
synthetic (see ``docs/engineering.md``).
"""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from tests.conftest import sqlite_engine as _sqlite_engine
from traccio.api.main import create_app
from traccio.core.config import get_settings
from traccio.db.models import AccountRow, CategoryBudgetRow, CategoryRow, TransactionRow
from traccio.db.repositories import set_tracking_start_date
from traccio.db.session import get_session
from traccio.domain.enums import AccountKind, KeyStrategy, PaletteColor, TransactionStatus

# September in Rome (UTC+2), sent as UTC instants the way the client's
# ``ISO8601DateFormatter`` encodes them.
_SEPTEMBER = {"start": "2026-08-31T22:00:00Z", "end": "2026-09-30T22:00:00Z"}
_IN_SEPTEMBER = datetime(2026, 9, 15, tzinfo=UTC)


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


def _category(engine: Engine, name: str, parent_id: UUID | None = None) -> UUID:
    with Session(engine) as session:
        row = CategoryRow(
            id=uuid4(),
            user_id=get_settings().dev_user_id,
            name=name,
            parent_id=parent_id,
            color=PaletteColor.SLATE,
            created_at=_IN_SEPTEMBER,
        )
        session.add(row)
        session.commit()
        return row.id


def _voucher_account(engine: Engine) -> UUID:
    with Session(engine) as session:
        row = AccountRow(
            id=uuid4(),
            user_id=get_settings().dev_user_id,
            connection_id=uuid4(),
            kind=AccountKind.VOUCHER,
            currency="EUR",
            identification_hash=f"HASH-{uuid4()}",
            name="Provider Account",
            alias=None,
            created_at=_IN_SEPTEMBER,
        )
        session.add(row)
        session.commit()
        return row.id


def _spend(
    engine: Engine,
    amount: int,
    *,
    category_id: UUID | None,
    when: datetime = _IN_SEPTEMBER,
    currency: str = "EUR",
    account_id: UUID | None = None,
) -> str:
    key = uuid4().hex
    with Session(engine) as session:
        row = TransactionRow(
            id=uuid4(),
            user_id=get_settings().dev_user_id,
            account_id=account_id or uuid4(),
            amount=amount,
            currency=currency,
            booked_at=when,
            value_date=when,
            description="TEST MERCHANT 01",
            display_description=None,
            status=TransactionStatus.BOOKED,
            entry_reference=key,
            stable_key=key,
            key_strategy=KeyStrategy.ENTRY_REFERENCE,
            confirmed_category_id=category_id,
        )
        session.add(row)
        session.commit()
        return str(row.id)


def _create(client: TestClient, category_id: UUID, amount: int) -> dict[str, object]:
    response = client.post("/budgets", json={"category_id": str(category_id), "amount": amount})
    assert response.status_code == 201
    body: dict[str, object] = response.json()
    return body


def test_budgets_measure_the_months_spending_root_as_rollup() -> None:
    engine = _sqlite_engine()
    food = _category(engine, "Test Food")
    groceries = _category(engine, "Test Groceries", parent_id=food)
    _spend(engine, -3000, category_id=food)
    _spend(engine, -4000, category_id=groceries)
    _spend(engine, -9999, category_id=groceries, when=datetime(2026, 8, 31, 12, tzinfo=UTC))
    client = _client(engine)
    _create(client, food, 10000)
    _create(client, groceries, 3500)

    response = client.get("/budgets", params=_SEPTEMBER)

    assert response.status_code == 200
    body = response.json()
    assert body["currency"] == "EUR"
    assert body["excluded_currencies"] == []
    by_category = {row["category_id"]: row for row in body["budgets"]}
    assert by_category[str(food)]["spent"] == 7000
    assert by_category[str(food)]["remaining"] == 3000
    assert by_category[str(groceries)]["spent"] == 4000
    assert by_category[str(groceries)]["over"] is True
    # Most used first.
    assert [row["category_id"] for row in body["budgets"]] == [str(groceries), str(food)]


def test_month_bounds_follow_the_clients_local_time() -> None:
    engine = _sqlite_engine()
    food = _category(engine, "Test Food")
    # 23:30 UTC on Aug 31 is already September in Rome.
    _spend(engine, -1000, category_id=food, when=datetime(2026, 8, 31, 23, 30, tzinfo=UTC))
    # 22:30 UTC on Sep 30 is already October in Rome.
    _spend(engine, -5000, category_id=food, when=datetime(2026, 9, 30, 22, 30, tzinfo=UTC))
    client = _client(engine)
    _create(client, food, 10000)

    [budget] = client.get("/budgets", params=_SEPTEMBER).json()["budgets"]

    assert budget["spent"] == 1000


def test_an_advance_counts_only_the_users_share() -> None:
    engine = _sqlite_engine()
    trips = _category(engine, "Test Trips")
    tx_id = _spend(engine, -10000, category_id=trips)
    client = _client(engine)
    assert (
        client.post(
            "/advances", json={"transaction_id": tx_id, "own_share": 2500, "participants": []}
        ).status_code
        == 201
    )
    _create(client, trips, 5000)

    [budget] = client.get("/budgets", params=_SEPTEMBER).json()["budgets"]

    assert budget["spent"] == 2500


def test_spending_before_tracking_start_is_not_counted() -> None:
    engine = _sqlite_engine()
    food = _category(engine, "Test Food")
    _spend(engine, -1000, category_id=food, when=datetime(2026, 9, 5, tzinfo=UTC))
    _spend(engine, -2000, category_id=food, when=datetime(2026, 9, 20, tzinfo=UTC))
    with Session(engine) as session:
        set_tracking_start_date(
            session, user_id=get_settings().dev_user_id, value=date(2026, 9, 10)
        )
        session.commit()
    client = _client(engine)
    _create(client, food, 10000)

    [budget] = client.get("/budgets", params=_SEPTEMBER).json()["budgets"]

    assert budget["spent"] == 2000


def test_voucher_spend_is_left_out_when_the_setting_is_on() -> None:
    engine = _sqlite_engine()
    food = _category(engine, "Test Food")
    _spend(engine, -1200, category_id=food, account_id=_voucher_account(engine))
    _spend(engine, -500, category_id=food)
    client = _client(engine)
    assert client.post("/settings/meal-vouchers", json={"enabled": True}).status_code == 200
    _create(client, food, 10000)

    [budget] = client.get("/budgets", params=_SEPTEMBER).json()["budgets"]

    assert budget["spent"] == 500


def test_other_currencies_are_reported_not_counted() -> None:
    engine = _sqlite_engine()
    food = _category(engine, "Test Food")
    _spend(engine, -1000, category_id=food)
    _spend(engine, -7000, category_id=food, currency="GBP")
    client = _client(engine)
    _create(client, food, 10000)

    body = client.get("/budgets", params=_SEPTEMBER).json()

    assert body["budgets"][0]["spent"] == 1000
    assert body["excluded_currencies"] == ["GBP"]


def test_no_budgets_is_an_empty_list() -> None:
    body = _client(_sqlite_engine()).get("/budgets", params=_SEPTEMBER).json()

    assert body == {"currency": "EUR", "budgets": [], "excluded_currencies": []}


def test_an_empty_period_is_rejected() -> None:
    response = _client(_sqlite_engine()).get(
        "/budgets", params={"start": _SEPTEMBER["end"], "end": _SEPTEMBER["start"]}
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "invalid_period"


def test_create_rejects_a_duplicate_an_unknown_category_and_a_non_positive_amount() -> None:
    engine = _sqlite_engine()
    food = _category(engine, "Test Food")
    client = _client(engine)
    created = _create(client, food, 10000)
    assert created["spent"] == 0
    assert created["remaining"] == 10000

    duplicate = client.post("/budgets", json={"category_id": str(food), "amount": 5000})
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "already_budgeted"

    unknown = client.post("/budgets", json={"category_id": str(uuid4()), "amount": 5000})
    assert unknown.status_code == 404

    other_food = _category(engine, "Test Other")
    zero = client.post("/budgets", json={"category_id": str(other_food), "amount": 0})
    assert zero.status_code == 422


def test_amount_can_be_changed_and_the_budget_removed() -> None:
    engine = _sqlite_engine()
    food = _category(engine, "Test Food")
    client = _client(engine)
    budget_id = _create(client, food, 10000)["id"]

    changed = client.post(f"/budgets/{budget_id}/amount", json={"amount": 25000})
    assert changed.status_code == 200
    assert changed.json()["amount"] == 25000
    [listed] = client.get("/budgets", params=_SEPTEMBER).json()["budgets"]
    assert listed["amount"] == 25000

    assert client.delete(f"/budgets/{budget_id}").status_code == 204
    assert client.get("/budgets", params=_SEPTEMBER).json()["budgets"] == []
    assert client.delete(f"/budgets/{budget_id}").status_code == 404
    assert client.post(f"/budgets/{uuid4()}/amount", json={"amount": 1}).status_code == 404


def test_another_users_budget_is_invisible() -> None:
    engine = _sqlite_engine()
    food = _category(engine, "Test Food")
    stranger_budget = uuid4()
    with Session(engine) as session:
        session.add(
            CategoryBudgetRow(
                id=stranger_budget,
                user_id=uuid4(),
                category_id=food,
                amount=1000,
                currency="EUR",
                created_at=_IN_SEPTEMBER,
                updated_at=_IN_SEPTEMBER,
            )
        )
        session.commit()
    client = _client(engine)

    assert client.get("/budgets", params=_SEPTEMBER).json()["budgets"] == []
    assert client.delete(f"/budgets/{stranger_budget}").status_code == 404


def test_deleting_a_category_removes_its_budget() -> None:
    engine = _sqlite_engine()
    food = _category(engine, "Test Food")
    client = _client(engine)
    _create(client, food, 10000)

    assert client.delete(f"/categories/{food}").status_code == 204

    with Session(engine) as session:
        assert session.scalars(select(CategoryBudgetRow)).all() == []
    assert client.get("/budgets", params=_SEPTEMBER).json()["budgets"] == []
