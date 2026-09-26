import Foundation

/// Recurring-series endpoints (ADR 0040) — one slice of `APIClientProtocol`.
public protocol RecurringAPI: Sendable {
    func recurringOverview() async throws -> RecurringOverviewResponse
    func recurringSuggestions() async throws -> [RecurringSuggestionResponse]
    func confirmRecurring(_ suggestion: RecurringSuggestionResponse) async throws
        -> RecurringSeriesResponse
    func rejectRecurring(_ suggestion: RecurringSuggestionResponse) async throws
    func deleteRecurring(id: UUID) async throws
}

extension APIClient: RecurringAPI {
    /// Confirmed series, the monthly fixed-cost total and the suggestion count.
    ///
    /// Mirrors `GET /recurring`. One call feeds both the Panoramica card and
    /// the Ricorrenti screen.
    public func recurringOverview() async throws -> RecurringOverviewResponse {
        try await get("recurring")
    }

    /// Detected series not yet confirmed or ignored.
    ///
    /// Mirrors `GET /recurring/suggestions`; detection only suggests.
    ///
    /// Returns
    /// -------
    /// The suggestions, most expensive per month first (empty if none).
    public func recurringSuggestions() async throws -> [RecurringSuggestionResponse] {
        let envelope: RecurringSuggestionsResponse = try await get("recurring/suggestions")
        return envelope.suggestions
    }

    /// Confirm a detected series so it is tracked.
    ///
    /// Mirrors `POST /recurring/confirm`: `409` if already confirmed, `422` if
    /// it no longer qualifies (a stale screen).
    ///
    /// Returns
    /// -------
    /// The created series with its current state.
    public func confirmRecurring(_ suggestion: RecurringSuggestionResponse) async throws
        -> RecurringSeriesResponse
    {
        try await post("recurring/confirm", body: RecurringSeriesRequest(suggestion))
    }

    /// Ignore a detected series so it is not suggested again.
    ///
    /// Mirrors `POST /recurring/reject`, `204 No Content`; idempotent.
    public func rejectRecurring(_ suggestion: RecurringSuggestionResponse) async throws {
        try await post("recurring/reject", body: RecurringSeriesRequest(suggestion))
    }

    /// Stop tracking a confirmed series.
    ///
    /// Mirrors `DELETE /recurring/{id}`, `204 No Content`. Not a dismissal: if
    /// the charges continue it may be suggested again.
    public func deleteRecurring(id: UUID) async throws {
        try await delete("recurring/\(id.uuidString)")
    }
}
