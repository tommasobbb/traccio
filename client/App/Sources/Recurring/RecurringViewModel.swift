import Foundation
import Observation
import TraccioCore

/// Drives `RecurringView` (ADR 0040): loads the confirmed series with the
/// monthly total, plus the pending suggestions, and confirms, ignores or
/// removes them.
///
/// All it does is call `APIClient` and hold the result — no derivation
/// (`docs/engineering.md`): the total, each series' status and next date all
/// come from the backend. After any write it re-fetches both lists rather
/// than patching them locally, since a confirm moves a suggestion into the
/// series list with server-derived figures. Nothing here logs a series:
/// names and amounts are sensitive (`docs/engineering.md`).
@MainActor
@Observable
final class RecurringViewModel {
    /// What the screen shows once loaded.
    struct Content: Equatable {
        let overview: RecurringOverviewResponse
        let suggestions: [RecurringSuggestionResponse]
    }

    /// Why an action failed, for the view to surface. Carries no response
    /// body — same shape as `TransfersViewModel.ActionFailure`.
    enum ActionFailure: Equatable {
        case generic
    }

    /// Current load state, observed by the view.
    private(set) var state: LoadState<Content> = .idle
    /// Set while a write is in flight, to disable every action rather than
    /// let two race.
    private(set) var isUpdating = false
    /// The most recent action failure, if any.
    private(set) var actionFailure: ActionFailure?
    /// Increments once per successful confirm — a `.sensoryFeedback` trigger,
    /// not a count anyone reads.
    private(set) var successTick = 0

    private let client: any APIClientProtocol
    /// Called after every successful write, so the caller can bump
    /// `DataFreshness.Scope.recurring` and the Panoramica card re-fetches.
    private let onChanged: () -> Void

    /// Create the view model.
    ///
    /// Parameters
    /// ----------
    /// client:
    ///     The API client to fetch through.
    /// onChanged:
    ///     Called after a successful confirm, ignore or remove.
    init(
        client: any APIClientProtocol = APIClient.current,
        onChanged: @escaping () -> Void = {}
    ) {
        self.client = client
        self.onChanged = onChanged
    }

    /// Fetch the overview and the suggestions together and publish them.
    func load() async {
        state.beginLoading()
        do {
            state = .loaded(try await fetch())
        } catch {
            guard !error.isCancellationError else { return }
            state = .failed
        }
    }

    /// Confirm `suggestion` so the series is tracked.
    func confirm(_ suggestion: RecurringSuggestionResponse) async {
        await performUpdate { client in
            _ = try await client.confirmRecurring(suggestion)
        }
        if actionFailure == nil { successTick += 1 }
    }

    /// Ignore `suggestion` so it is not suggested again.
    func reject(_ suggestion: RecurringSuggestionResponse) async {
        await performUpdate { client in try await client.rejectRecurring(suggestion) }
    }

    /// Stop tracking `series`.
    func remove(_ series: RecurringSeriesResponse) async {
        await performUpdate { client in try await client.deleteRecurring(id: series.id) }
    }

    private func fetch() async throws -> Content {
        async let overview = client.recurringOverview()
        async let suggestions = client.recurringSuggestions()
        return try await Content(overview: overview, suggestions: suggestions)
    }

    /// Guard against overlap, run `write`, then re-fetch — or record
    /// `actionFailure` and leave the screen as it was.
    private func performUpdate(
        _ write: (any APIClientProtocol) async throws -> Void
    ) async {
        guard !isUpdating else { return }
        isUpdating = true
        defer { isUpdating = false }
        actionFailure = nil

        do {
            try await write(client)
        } catch {
            actionFailure = .generic
            return
        }
        onChanged()
        // The write landed; a failed re-fetch keeps the stale list rather
        // than blanking the screen — pull-to-refresh recovers it.
        if let content = try? await fetch() {
            state = .loaded(content)
        }
    }
}

/// Drives `RecurringCard` on Panoramica: just `GET /recurring`.
@MainActor
@Observable
final class RecurringCardModel {
    /// The overview, or `nil` before the first load or after a failure —
    /// the card is optional, so a failure hides it rather than showing an
    /// error on the dashboard.
    private(set) var overview: RecurringOverviewResponse?

    private let client: any APIClientProtocol

    init(client: any APIClientProtocol = APIClient.current) {
        self.client = client
    }

    func load() async {
        do {
            overview = try await client.recurringOverview()
        } catch {
            guard !error.isCancellationError else { return }
            overview = nil
        }
    }
}
