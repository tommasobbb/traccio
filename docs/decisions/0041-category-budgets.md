# 0041 — Category budgets: a monthly cap, progress read from the dashboard's own figures

Status: accepted
Date: 2026-09-26

## Context

After fixed costs (ADR 0040), the next question is "am I spending more than
I meant to on X this month?". The glossary already defined a budget as "a
user-defined spending limit for a `Category` over a period", computed from
effective categories. The backlog had it as `[ ] Budgets`, deferred to M4;
it was pulled forward at the 2026-09-26 brainstorm, after Ricorrenti.

The product decisions were taken with the user before any code:

- **Per category, monthly.** One fixed amount per category, the same every
  month until changed. No overall cap.
- **No rollover.** Each calendar month starts from zero.
- **A dedicated screen only.** No card on Panoramica, no bars in its
  category list.
- **"Spendibile" (income − fixed costs − already spent) later**, as its own
  batch.

## Decision

### 1. A budget stores only the cap

`category_budgets(user_id, category_id, amount, currency, created_at,
updated_at)`, unique on `(user_id, category_id)`. No period, no "spent"
column. The currency is the base currency (`fx_base_currency`) at creation.
Deleting a category removes its budget explicitly in `delete_category`,
alongside its rules — no DB cascade, same portability reason.

### 2. "Spent" is the dashboard's own figure

`services/budgets.py::budget_overview` runs the same pipeline as
`GET /dashboard/summary`:

- tracking-start clamp (`domain/tracking.py::clamp_period_start`, now shared
  by both);
- advances at the user's share (`spending_shares`);
- meal-voucher spend left out when that setting is on (ADR 0029);
- `summarize` → `by_category` in the base currency.

`domain/budgets.py::budget_progress` reads it: a **root** budget reads the
root's rollup (itself plus every child), a **child** budget reads that
child alone. Budgeting a root and one of its children at once is allowed;
there is no grand total, so nothing is double-counted. Refunds are not
netted against spending inside a category, exactly as on Panoramica, so
the two screens never disagree.

### 3. The client sends its local month

`GET /budgets?start&end` takes the device's local month as UTC instants,
the same way the dashboard period is sent, instead of a `month=` +
timezone pair the server would have to resolve. Budgets come back most-used
first (`spent / amount` descending), with `spent`, `remaining` (negative
once over) and `over`.

### 4. Base currency only, said out loud

Only base-currency movements count. Any other currency with spending in the
period is returned in `excluded_currencies`, and the screen says those
movements are not included. A budget whose currency no longer matches the
base (the setting changed) is ignored.

### 5. Writes

`POST /budgets` (409 `already_budgeted`, 404 unknown category, 422 for an
amount ≤ 0), `POST /budgets/{id}/amount` (the house POST-sub-resource
convention, no PATCH), `DELETE /budgets/{id}`.

### 6. Screen

Altro ▸ Budget. A month strip (no paging into a month that hasn't begun),
one row per budget: category tile and name (with the parent's name for a
child), "speso di budget", a thin bar, "Restano X" / "Sforato di X". Tap →
Movimenti filtered to the category and month; "…" → edit amount or remove.
The screen reloads on the `.dashboard` freshness scope, since any write
that changes a category total changes "spent". Nothing else reads budgets,
so there is no `.budgets` scope.

**Colour:** "dose, non tinta". The bar is `inkTertiary` on the neutral
track. Once over, it — and the "Sforato di" line — turn to the semantic
**warning** colour, not red: `docs/design/tokens.md` reserves red for
category iconography and keeps spending in ink. Amounts stay ink.

## Alternatives rejected

- **Storing "spent" or a per-month row.** It would go stale on every
  category confirm, advance or transfer, and ADR 0007's "derive from
  `effective_amount`" rule would have a second writer.
- **A separate spending query for budgets.** It would drift from
  Panoramica's figure the first time either changed.
- **Red for an overrun.** Contradicts the tokens' "spending stays in ink,
  never red"; the warning colour already means "look at this".
- **A Panoramica card now.** Declined by the user for this batch.

## Deferred

- "Spendibile" — income minus active fixed costs (ADR 0040) minus spending
  so far. Needs income series, which ADR 0040 leaves out.
- Rollover, an overall monthly cap, and weekly or yearly budgets.
- FX-converted spending (ADR 0021) for non-base currencies.
- Over-budget notifications (local notifications are parked).
