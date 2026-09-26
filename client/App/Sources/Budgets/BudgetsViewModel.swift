import Foundation
import Observation
import TraccioCore

/// Drives `BudgetsView` (ADR 0041): loads the month's budgets with the
/// category list, pages between months, and creates, changes or removes a
/// budget.
///
/// No derivation (`docs/engineering.md`): "spent", "remaining" and "over"
/// all come from the backend; `TraccioCore.budgetRows` only joins in the
/// category's name and colour. After any write it re-fetches rather than
/// patching locally, since a new budget's "spent" is only known server-side.
/// Nothing here logs a budget: amounts are sensitive.
@MainActor
@Observable
final class BudgetsViewModel {
    /// What the screen shows once loaded.
    struct Content: Equatable {
        let overview: BudgetOverviewResponse
        let categories: [CategoryResponse]

        var rows: [BudgetRow] {
            TraccioCore.budgetRows(overview.budgets, categories: categories)
        }

        /// Categories that already have a budget — the editor greys them out.
        var budgetedCategoryIDs: Set<UUID> {
            Set(overview.budgets.map(\.categoryID))
        }
    }

    /// Why an action failed, for the view to surface.
    enum ActionFailure: Equatable {
        /// `409 already_budgeted` — a stale screen; the re-fetch fixes it.
        case alreadyBudgeted
        case generic
    }

    /// Current load state, observed by the view.
    private(set) var state: LoadState<Content> = .idle
    /// The month shown.
    private(set) var period: CalendarPeriod
    /// Set while a write is in flight.
    private(set) var isUpdating = false
    /// The most recent action failure, if any.
    private(set) var actionFailure: ActionFailure?

    private let client: any APIClientProtocol
    private let now: () -> Date

    /// Create the view model.
    ///
    /// Parameters
    /// ----------
    /// client:
    ///     The API client to fetch through.
    /// period:
    ///     The month to show first. Defaults to the current one.
    /// now:
    ///     The clock `canGoToNext` reads; injectable for tests.
    init(
        client: any APIClientProtocol = APIClient.current,
        period: CalendarPeriod = .current(),
        now: @escaping () -> Date = Date.init
    ) {
        self.client = client
        self.period = period
        self.now = now
    }

    /// The loaded content, or `nil` while loading or after a failure.
    var content: Content? {
        if case .loaded(let content) = state { content } else { nil }
    }

    /// Whether the next month has already begun.
    var canGoToNext: Bool {
        !period.next().isEntirelyAfter(now())
    }

    /// Fetch the month's budgets and the categories, and publish them.
    func load() async {
        state.beginLoading()
        do {
            state = .loaded(try await fetch())
        } catch {
            guard !error.isCancellationError else { return }
            state = .failed
        }
    }

    /// Step to the previous month and reload.
    func goToPrevious() async {
        period = period.previous()
        await load()
    }

    /// Step to the next month and reload; a no-op past the current month.
    func goToNext() async {
        guard canGoToNext else { return }
        period = period.next()
        await load()
    }

    /// Budget `categoryID` at `amount` minor units a month.
    ///
    /// Returns
    /// -------
    /// Whether the write landed, so the editor sheet knows to close.
    @discardableResult
    func create(categoryID: UUID, amount: Int) async -> Bool {
        await performUpdate { client in
            _ = try await client.createBudget(categoryID: categoryID, amount: amount)
        }
    }

    /// Change `budget`'s monthly cap.
    @discardableResult
    func setAmount(_ budget: BudgetResponse, amount: Int) async -> Bool {
        await performUpdate { client in
            _ = try await client.setBudgetAmount(id: budget.id, amount: amount)
        }
    }

    /// Stop budgeting `budget`'s category.
    @discardableResult
    func remove(_ budget: BudgetResponse) async -> Bool {
        await performUpdate { client in try await client.deleteBudget(id: budget.id) }
    }

    /// Clear a surfaced failure, e.g. when the editor sheet is dismissed.
    func clearFailure() {
        actionFailure = nil
    }

    /// The Movimenti filter for a budget's category over the month shown —
    /// `GET /transactions?category_id=` rolls a root up to its children, so
    /// it lists exactly what the budget counts.
    func drillThroughFilter(categoryID: UUID) -> TransactionFilter {
        TransactionFilter(category: .some(categoryID), start: period.start, end: period.end)
    }

    private func fetch() async throws -> Content {
        async let overview = client.budgetOverview(start: period.start, end: period.end)
        async let categories = client.categories()
        return try await Content(overview: overview, categories: categories)
    }

    /// Guard against overlap, run `write`, then re-fetch — or record
    /// `actionFailure` and leave the screen as it was.
    private func performUpdate(
        _ write: (any APIClientProtocol) async throws -> Void
    ) async -> Bool {
        guard !isUpdating else { return false }
        isUpdating = true
        defer { isUpdating = false }
        actionFailure = nil

        do {
            try await write(client)
        } catch {
            actionFailure = Self.failure(for: error)
            // A 409 means the screen was stale: refresh it so the conflict
            // is visible.
            if actionFailure == .alreadyBudgeted, let content = try? await fetch() {
                state = .loaded(content)
            }
            return false
        }
        if let content = try? await fetch() {
            state = .loaded(content)
        }
        return true
    }

    private static func failure(for error: Error) -> ActionFailure {
        if case APIError.badStatus(409) = error { return .alreadyBudgeted }
        return .generic
    }
}
