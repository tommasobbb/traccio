# 0040 — Recurring series: keyed on a normalized description, computed on read

Status: accepted
Date: 2026-09-26

## Context

"How much do I pay every month no matter what?" is the question behind
fixed costs, price-increase alerts, a spendable-this-month figure and,
later, budgets. Traccio could not answer it: nothing marked a payment as
recurring, and no bank does either. The backlog already framed it as "pure
function, suggestion-only — same shape as `detect_transfers`".

Two facts shaped the design:

- **There is no counterparty column.** `Transaction.description` is the
  remittance text if the bank sent one, otherwise the counterparty name
  (`providers/enable_banking/transactions.py`). The same payee arrives as
  `Iliad`, as `PAGAMENTO ADUE COD. DISP.: <ref> NOME: ILIAD MANDATO: <ref>`,
  or as `PAGAMENTO POS … PRESSO <merchant>`, with a different reference
  every month.
- **One payee can have several series.** Two phone lines on the same
  operator are two charges, of two amounts, on the same key.

## Decision

### 1. A series is identified by (series key, currency, anchor amount), not by transaction ids

`domain/recurring.py::normalize_series_key` casefolds the description,
prefers a labelled counterparty field (`NOME:`, `PRESSO`), strips
payment-method boilerplate, and drops every token that contains a digit or
is one character long (dates, times, card masks, mandate and transfer
references, store numbers). Consecutive duplicate tokens collapse
(`1234/PAYPAL PayPal` → `paypal`). A confirmed series stores that key, the
currency, and an **anchor amount** (the typical charge at confirmation);
occurrences are re-matched on every read by key + currency + amount within
**±25%** of the anchor.

Consequences:

- Neither `recurring_series` nor `recurring_dismissals` references
  `transactions`, so the disconnect purge (ADR 0039) and
  `transaction_is_linked` need no changes, and a new charge joins its series
  with no write.
- Changing the normaliser would orphan stored keys. Every row stores the
  `key_version` it was produced under (`KEY_VERSION`, currently 1); a series
  from an older version reads as `not_found` rather than silently matching
  the wrong charges, and old dismissals are ignored. Bump the version with
  any change to the normaliser's output.

### 2. Detection rules

Over personal (`role=personal`), non-rejected, dated **outflows** floored at
the tracking start, grouped by (key, currency):

- **Amount clusters.** Greedy over ascending amounts; a cluster survives only
  if every member is within **±10%** of its median. Two plans on one payee
  become two clusters.
- **Cadence** from the median gap: weekly 6–8 days, monthly 25–35, yearly
  350–380; at least 80% of the gaps inside the band; at least 4 / 3 / 2
  occurrences respectively.
- **Still running:** the last occurrence is at most 1.5 periods old.
- Clusters matching a confirmed series or a dismissal (±25% of its anchor)
  are not suggested.

Output order is deterministic (monthly cost desc, then key). Income series
(salary) are deliberately out of scope for this batch.

### 3. Computed on request, not on sync

Same posture as transfers (ADR 0005 §3, ADR 0025): `GET /recurring` and
`GET /recurring/suggestions` recompute from the transactions since the
tracking start. Grouping is O(n log n) and cheap next to the transfer
detector; precomputing on sync stays deferred with it.

### 4. Confirmed series are derived, not frozen

A confirmed series keeps its confirmed cadence (an irregular month does not
make it vanish) but its figures come from the latest matching charge:
`amount`, `monthly_amount` (weekly × 52/12, yearly / 12, round half to
even), `next_expected_date` (calendar-aware), and a `status` —
`active`, `stopped` (no charge for 1.5 periods) or `not_found`. Only active
series in the base currency (`fx_base_currency`) are summed into
`monthly_total`; others are listed but not summed.

### 5. API and client

- `GET /recurring` → series + `monthly_total` + `suggestion_count`, so the
  Panoramica card and the screen need one call.
- `GET /recurring/suggestions`; `POST /recurring/confirm` and
  `POST /recurring/reject` take the suggestion's `(series_key, currency,
  typical_amount)`; confirm re-runs detection so cadence, anchor and label
  come from the server (`409 already_confirmed`, `422 not_detected`).
- `DELETE /recurring/{id}` stops tracking. It does not dismiss: if the
  charges continue the series is suggested again.
- Client: a `.flush` "Costi fissi" card under the stats card on Panoramica,
  accent only while suggestions are pending, opening a Ricorrenti screen.
  A new `DataFreshness.Scope.recurring`: these writes change no dashboard
  total, so they do not bump `.dashboard`.

## Alternatives rejected

- **Foreign keys to member transactions.** Would need a write per new
  charge and a join into every purge path, for no benefit over re-matching.
- **Keying on the raw description.** Monthly references make every charge
  unique; nothing would ever group.
- **Precompute on sync.** Adds a write path and staleness for a
  computation that is cheap on read.

## Deferred

Price-increase alerts, forecast / "spendibile", income series, merging two
keys that are the same payee, and budgets (which build on this).
