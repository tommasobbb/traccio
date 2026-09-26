# 0039 — Disconnecting a bank: delete, not sync-side unlinking

Status: accepted
Date: 2026-09-26

## Context

Connecting FinecoBank (to check whether its securities-only account was
reachable at all — it is not: PSD2/XS2A only ever exposes payment accounts,
and the session came back with zero accounts) surfaced a real gap: **there
was no way to remove a bank connection.** `api/routers/connections.py`
exposed `POST /connections/institutions`, `POST /connections`,
`GET /connections/callback`, `POST /{id}/sync`, `POST /{id}/reauthorize`,
and `POST /connections/backfill-logos` — no `DELETE`. `DELETE
/accounts/{id}` exists, but its own docstring says a synced account is
"removed only by the connection flow, never here"; that flow was never
built. The connection sits `active`, contributes nothing, and will start
asking to be re-authorized once its 180-day consent lapses — for a bank that
never gave anything.

The gap is general, not specific to Fineco: anyone who authorizes the wrong
bank in the picker is stuck with it forever today.

Two existing rules pull in different directions once "delete a connection"
means "with data under it":

- **`AccountSource` is derived, never stored** (ADR 0020):
  `domain/accounts.py::account_source` reads only `connection_id is None`.
  Nulling a synced account's `connection_id` to "unlink" it would silently
  turn it manual — and `api/routers/transactions.py` decides on exactly that
  signal whether a movement may be edited or deleted. Unlinking would make
  hundreds of bank-sourced movements hand-editable, the thing ADR 0019 spent
  a one-off repair script to avoid relaxing.
- **"Financial data is never cascade-deleted out from under the user"**
  (the rule behind `409 account_not_empty` and `409 category_in_use`). Taken
  literally with no exception, a connection that ever synced a single
  transaction becomes permanently undeletable, since a synced transaction
  has no delete endpoint of its own to empty it with first.

## Decision

### 1. Delete, never unlink

Rejected sganciare (nulling `connection_id`/`identification_hash` to turn a
synced account "manual" in place, keeping its history). Beyond the
edit/delete gate above, it also breaks re-adoption: `upsert_account` matches
future syncs on `(user_id, identification_hash)`, and `Account`'s validator
requires that pair both-set-or-both-`None` — unlinking would have to null the
hash too, so reconnecting the same bank later could never recognize the
account again and would create a duplicate. A real `DELETE` sidesteps all of
it: the rows are gone, not reinterpreted.

### 2. The "never cascade-delete" rule bends only under an explicit, informed opt-in

`DELETE /connections/{connection_id}`:

- A connection with **no transaction under any of its accounts** — the
  Fineco case, and the general "wrong bank" case before a first sync — is
  deleted outright. Nothing to lose, nothing to ask about.
- A connection that holds at least one transaction is refused
  (`409 connection_not_empty`) unless the caller passes `?purge=true`. A new
  `GET /connections/{connection_id}/deletion-preview` (counts: accounts,
  transactions, transfers, advances) exists so the client shows what purging
  removes *before* the user opts in — the same shape a destructive action
  earns elsewhere in this codebase, just surfaced as a read instead of a
  dry-run flag, since nothing here is written either way until the real
  call.
- `purge` is a query parameter, not a request body. A DELETE's body is atypical
  and this client is otherwise JSON-only for its request bodies, not its query
  strings — a boolean flag is exactly what a query parameter is for, and it
  keeps the plain "delete an empty connection" call bodyless.

### 3. The cascade order, and why each step is what it is

New module `services/connections.py` (mirrors `services/sync.py`'s shape:
orchestrates I/O, does not commit — the router does). Given the connection's
account ids and, from those, its transaction ids:

1. **Transfers, then dismissals.** Neither `transfers.outgoing/incoming_transaction_id`
   nor `transfer_dismissals.transaction_id_a/_b` is nullable — a leg being
   deleted takes the row with it. Deleted outright, unlike
   `DELETE /transfers/{id}`, which reverts each leg's `role` to `personal`
   first: here the legs themselves are about to be deleted too, so there is
   no `role` left to revert.
2. **Advances whose own transaction is here.** `advances.transaction_id` is
   not nullable either, so the advance goes whole — with it, its
   participants and reimbursements (`delete_advances_by_ids`, the bulk form
   of the existing `delete_advance`).
3. **Reimbursements whose transaction link is here but whose advance is not.**
   The one case step 2 does not cover: a reimbursement's *own*
   `transaction_id` can point at this connection even though its *advance*
   lives elsewhere (a different, unrelated account) — the advance's outgoing
   transaction is not being deleted, so the advance survives. Deleting the
   reimbursement would silently erase money the user recorded as paid back;
   instead its `transaction_id` is nulled, degrading it to the manual-cash-entry
   shape `ReimbursementRow` already supports. This is the one place the
   "never cascade-delete financial data" rule is honoured by *degrading* a
   row instead of refusing the whole operation — the reimbursement's amount,
   the fact it happened, survives; only the evidentiary link to a transaction
   that no longer exists does not.
4. **Event membership on the remaining transactions is cleared, the event
   is not touched.** Exactly `delete_event`'s existing rule (`docs/domain.md`:
   "an event's members survive with `event_id` reset to `None`"), applied in
   bulk to a batch of transactions instead of one event's members.
5. **Transactions, then accounts.** Nothing points at either any more.
6. **The connection's `sync_runs` history.** `sync_runs.connection_id` is a
   non-nullable foreign key, so this must run before the connection row
   drops. It is operational telemetry, not financial data, so it is deleted
   outright rather than orphaned or preserved.
7. **Provider consent revocation, best-effort.** `BankProvider` gains
   `revoke_authorization(credentials)`; the Enable Banking adapter calls the
   documented `DELETE /sessions/{session_id}` ("PSU's bank consent will be
   closed automatically if possible"). A `ProviderError` here is caught and
   logged, never raised: a connection that cannot be deleted locally because
   the bank is unreachable would be worse than a consent that lingers until
   it expires on its own (180 days, already the status quo for every
   connection today).
8. **The connection row.**

Every repository function this needs is a bulk sibling of one that already
exists for the single-row case (`delete_transfer` → `delete_transfers_by_ids`,
`delete_advance` → `delete_advances_by_ids`, `delete_event`'s member-clearing
→ `clear_event_membership_for_transactions`), scoped by `user_id` the same
way, executing plain `DELETE`/`UPDATE` in the repository layer rather than a
database `ON DELETE CASCADE` — consistent with every other parent/child
relationship in this schema (`db/models/advances.py`, `events.py`,
`rules.py`: "handled in the repository, not a DB cascade, to stay portable"
across SQLite and PostgreSQL).

## Consequences

- The Fineco connection (and any future "wrong bank" or "bank exposes
  nothing" connection) can finally be removed, with `purge` never needed for
  the common empty case.
- A connection with real history can be removed too, but only after the
  client has shown the user what that costs (`deletion-preview`) and the
  user has explicitly said "yes, all of it."
- An event is the one entity that outlives a connection's deletion by
  design — its grouping survives with fewer (possibly zero) members, matching
  how it already survives one member's deletion today.
- A reimbursement whose advance sits on a surviving account can outlive the
  connection its transaction link pointed at, now recorded as a manual cash
  entry. This is a genuine, if rare, behavior a user could notice: "the
  transaction is gone but the reimbursement I logged against it is still
  there." It is the intended trade-off (never silently discard a recorded
  repayment) rather than an oversight.
- No behavior change for `sync`, `reauthorize`, or any other existing
  connection endpoint.

## Alternatives considered

- **Unlink instead of delete** (null `connection_id`/`identification_hash`,
  keep the accounts and transactions as manual history). Rejected — see
  Context: it makes synced movements hand-editable and blocks clean
  re-adoption on a future reconnect.
- **Refuse to delete a non-empty connection outright, no `purge` escape
  hatch.** Rejected — it would make a connection that ever synced a single
  transaction permanently undeletable, since (unlike a manual account) a
  synced transaction has no standalone delete endpoint to empty it with
  first.
- **A `DELETE` request body (`{"purge": true}`) instead of a query
  parameter.** Considered, since this client's other endpoints are
  JSON-body-only. Rejected for this one case: `purge` is a single boolean
  flag on an otherwise bodyless delete, which is exactly what a query
  parameter is for, and it avoids forcing a body onto the common "delete an
  empty connection" call that needs no flag at all.
- **Skip the deletion-preview endpoint; let the client just show the `409`'s
  fact that the connection is non-empty.** Rejected — a confirmation dialog
  that cannot say *how much* is being deleted is not an informed opt-in, and
  `purge=true` is irreversible.

## Revisit when

- A second bank provider is added: `revoke_authorization` is already on the
  `BankProvider` interface, so it needs an implementation, not a new call
  site.
- The client ships its confirmation dialog against `deletion-preview` — the
  exact wording/threshold for when to show it (e.g. always vs. only above
  some count) is a client-side decision, not something this ADR fixes.
  **Settled 2026-09-26**: it's `DisconnectConfirmationSheet`, a sheet rather
  than a dialog — always shown, loading its own preview once presented,
  since the wording above already always distinguishes the empty case from
  the real-history one. Two reasons pushed it off `.confirmationDialog`
  specifically, not just any dialog shape: this feature's own commit
  history (`b7d04c5`, `0d62ac3`) already found a `Menu → confirmationDialog`
  handoff unreliable on a real device once its state was assigned after an
  `await`, and separately `.confirmationDialog` itself was reported
  floating mid-screen on iPhone rather than anchoring to the bottom
  (`docs/design/tokens.md`'s "A destructive confirmation is an `.alert`"
  note, which moved every *other* destructive confirmation in the app to
  `.alert` instead — a sheet was the better fit here specifically because
  ADR 0039 already wanted the preview counts shown, which neither an alert
  nor a dialog's one-line message can hold as legibly).
