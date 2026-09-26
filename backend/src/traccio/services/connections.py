"""Orchestrate disconnecting a bank: preview its contents, then delete (ADR 0039).

Nothing in this codebase could remove a bank connection before this module:
``api/routers/connections.py`` exposed authorize/sync/reauthorize/list, and
``DELETE /accounts/{id}`` explicitly refused a synced account
(``409 account_not_manual``) — its own docstring says removing a synced
account is "the connection flow['s]" job, which did not yet exist. A
connection with no data under it (the common case: the user picked the wrong
bank, or — as with a securities-only account — the bank exposes nothing at
all) should simply go away; one with real history needs the user to see what
they are about to lose before it does.

Two operations, both scoped by ``user_id``:

- :func:`preview_connection_deletion` — read-only counts for the client's
  confirmation dialog.
- :func:`delete_connection` — refuses on a connection with any transaction
  unless ``purge=True``, then cascades through every table that references
  the connection's accounts or transactions, exactly as
  ``docs/decisions/0039-disconnecting-a-bank.md`` lays out: transfers and
  dismissals (not nullable on either side) are deleted outright; an advance
  whose own transaction is being removed is deleted whole, with its
  participants and reimbursements; a reimbursement whose *own* transaction
  link is being removed but whose advance is not degrades to a manual cash
  entry rather than disappearing; an event survives with its membership on
  these rows cleared. Every write is a repository call already scoped by
  ``user_id`` — this module supplies the order, not raw SQL.

Like ``services/sync.py``, this module orchestrates real I/O (queries the
database, calls the bank adapter) and does not commit — the caller
(``api/routers/connections.py``) owns the transaction boundary.
"""

from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from traccio.core.crypto import TokenCipher
from traccio.core.logging import get_logger
from traccio.db.repositories import (
    clear_event_membership_for_transactions,
    clear_reimbursement_transaction_links,
    delete_accounts_by_ids,
    delete_advances_by_ids,
    delete_connection_row,
    delete_sync_runs_for_connection,
    delete_transactions_by_ids,
    delete_transfer_dismissals_by_ids,
    delete_transfers_by_ids,
    get_connection,
    get_connection_credentials,
    list_accounts_for_connection,
    list_advance_ids_for_transactions,
    list_transaction_ids_for_accounts,
    list_transfer_dismissal_ids_for_transactions,
    list_transfer_ids_for_transactions,
)
from traccio.providers.base import BankProvider, ProviderError

logger = get_logger(__name__)


class ConnectionDeletionError(ValueError):
    """Base for a connection deletion that could not proceed.

    Distinct subclasses, not a shared reason code (the same choice
    ``services/sync.py::SyncError`` makes and explains) — each maps to a
    different HTTP status in the router.
    """


class ConnectionNotFoundError(ConnectionDeletionError):
    """No connection with this id belongs to the user."""


class ConnectionNotEmptyError(ConnectionDeletionError):
    """The connection has at least one transaction and ``purge`` was not set.

    "Financial data is never cascade-deleted out from under the user" without
    an explicit, informed opt-in (``409 account_not_empty`` / ``409
    category_in_use`` apply the same stance elsewhere) — a caller must pass
    ``purge=True``, typically after showing the user
    :func:`preview_connection_deletion`'s counts.
    """


class DeletionPreview(BaseModel):
    """What deleting one connection would remove, for a confirmation dialog.

    Attributes
    ----------
    accounts : int
        How many accounts the connection owns.
    transactions : int
        How many transactions those accounts hold, combined.
    transfers : int
        How many confirmed transfers (ADR 0022) have a leg among them.
    advances : int
        How many advances (ADR 0004) are on one of them.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    accounts: int
    transactions: int
    transfers: int
    advances: int


def preview_connection_deletion(
    session: Session, *, user_id: UUID, connection_id: UUID
) -> DeletionPreview:
    """Count what deleting a connection would remove, without changing anything.

    Parameters
    ----------
    session : Session
        Active database session.
    user_id : UUID
        The user the connection belongs to.
    connection_id : UUID
        The connection to preview.

    Returns
    -------
    DeletionPreview
        The counts a confirmation dialog shows before the user opts into
        ``purge=True``.

    Raises
    ------
    ConnectionNotFoundError
        No connection with ``connection_id`` belongs to ``user_id``.
    """
    if get_connection(session, user_id=user_id, connection_id=connection_id) is None:
        raise ConnectionNotFoundError("unknown connection")

    account_ids = [
        account.id
        for account in list_accounts_for_connection(
            session, user_id=user_id, connection_id=connection_id
        )
    ]
    transaction_ids = list_transaction_ids_for_accounts(
        session, user_id=user_id, account_ids=account_ids
    )
    transfer_ids = list_transfer_ids_for_transactions(
        session, user_id=user_id, transaction_ids=transaction_ids
    )
    advance_ids = list_advance_ids_for_transactions(
        session, user_id=user_id, transaction_ids=transaction_ids
    )
    return DeletionPreview(
        accounts=len(account_ids),
        transactions=len(transaction_ids),
        transfers=len(transfer_ids),
        advances=len(advance_ids),
    )


def delete_connection(
    session: Session,
    *,
    user_id: UUID,
    connection_id: UUID,
    purge: bool,
    provider: BankProvider,
    cipher: TokenCipher,
) -> None:
    """Delete a connection, cascading through its data only if ``purge`` is set.

    Empties the connection in dependency order (transfers and dismissals,
    then advances with their participants and reimbursements, then
    reimbursement links and event membership on the remaining transactions,
    then the transactions themselves, then the accounts), removes its
    ``sync_runs`` history, attempts to revoke the provider consent
    (best-effort — see :meth:`~traccio.providers.base.BankProvider.revoke_authorization`),
    and finally deletes the connection row. A connection with no
    transactions takes the exact same path with every cascade step a no-op,
    so an empty connection (e.g. a bank that exposed no accounts at all) is
    deleted with ``purge=False``.

    Parameters
    ----------
    session : Session
        Active database session. Not committed here — the caller (the
        router) owns the transaction boundary.
    user_id : UUID
        The user the connection belongs to.
    connection_id : UUID
        The connection to delete.
    purge : bool
        Explicit opt-in to delete a connection that has at least one
        transaction. Ignored (nothing to refuse) when the connection is
        already empty.
    provider : BankProvider
        The bank adapter, used to best-effort revoke the consent.
    cipher : TokenCipher
        Decrypts the stored consent secret, if any, to pass to the provider.

    Raises
    ------
    ConnectionNotFoundError
        No connection with ``connection_id`` belongs to ``user_id``.
    ConnectionNotEmptyError
        The connection has a transaction and ``purge`` is ``False``.
    """
    if get_connection(session, user_id=user_id, connection_id=connection_id) is None:
        raise ConnectionNotFoundError("unknown connection")

    account_ids = [
        account.id
        for account in list_accounts_for_connection(
            session, user_id=user_id, connection_id=connection_id
        )
    ]
    transaction_ids = list_transaction_ids_for_accounts(
        session, user_id=user_id, account_ids=account_ids
    )
    if transaction_ids and not purge:
        raise ConnectionNotEmptyError("connection_not_empty")

    if transaction_ids:
        transfer_ids = list_transfer_ids_for_transactions(
            session, user_id=user_id, transaction_ids=transaction_ids
        )
        delete_transfers_by_ids(session, user_id=user_id, transfer_ids=transfer_ids)

        dismissal_ids = list_transfer_dismissal_ids_for_transactions(
            session, user_id=user_id, transaction_ids=transaction_ids
        )
        delete_transfer_dismissals_by_ids(session, user_id=user_id, dismissal_ids=dismissal_ids)

        advance_ids = list_advance_ids_for_transactions(
            session, user_id=user_id, transaction_ids=transaction_ids
        )
        delete_advances_by_ids(session, user_id=user_id, advance_ids=advance_ids)

        # Any advance in transaction_ids's own transaction is gone by now; a
        # reimbursement whose *own* transaction link is in transaction_ids but
        # whose advance was not (a different account) survives, downgraded to
        # a manual cash entry rather than deleted.
        clear_reimbursement_transaction_links(
            session, user_id=user_id, transaction_ids=transaction_ids
        )
        clear_event_membership_for_transactions(
            session, user_id=user_id, transaction_ids=transaction_ids
        )
        delete_transactions_by_ids(session, user_id=user_id, transaction_ids=transaction_ids)

    delete_accounts_by_ids(session, user_id=user_id, account_ids=account_ids)
    delete_sync_runs_for_connection(session, connection_id=connection_id)

    encrypted = get_connection_credentials(session, user_id=user_id, connection_id=connection_id)
    if encrypted is not None:
        try:
            provider.revoke_authorization(credentials=cipher.decrypt(encrypted))
        except ProviderError as exc:
            # Best-effort (BankProvider.revoke_authorization's contract): the
            # bank being unreachable must never block the local deletion. The
            # message is value-free by the adapter's own contract, so it is
            # safe to log.
            logger.warning(
                "connections.revoke_failed", connection_id=str(connection_id), reason=str(exc)
            )

    delete_connection_row(session, user_id=user_id, connection_id=connection_id)
