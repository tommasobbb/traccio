import Foundation
import TraccioCore

/// `RecurringAPI` stub, mirroring `APIClient+Recurring.swift`.
extension FakeAPIClient {
    func setRecurringOverview(_ overview: RecurringOverviewResponse) {
        recurringOverviewToReturn = overview
    }

    func setRecurringOverviewError(_ error: Error?) {
        recurringOverviewError = error
    }

    func setRecurringSuggestions(_ suggestions: [RecurringSuggestionResponse]) {
        recurringSuggestionsToReturn = suggestions
    }

    func setRecurringWriteError(_ error: Error?) {
        recurringWriteError = error
    }

    func recurringOverview() async throws -> RecurringOverviewResponse {
        recurringOverviewFetchCount += 1
        if let recurringOverviewError { throw recurringOverviewError }
        return recurringOverviewToReturn
    }

    func recurringSuggestions() async throws -> [RecurringSuggestionResponse] {
        recurringSuggestionsToReturn
    }

    func confirmRecurring(_ suggestion: RecurringSuggestionResponse) async throws
        -> RecurringSeriesResponse
    {
        if let recurringWriteError { throw recurringWriteError }
        confirmedRecurringKeys.append(suggestion.seriesKey)
        return RecurringSeriesResponse(
            id: UUID(), displayName: suggestion.displayName, cadence: suggestion.cadence,
            currency: suggestion.currency, status: .active, amount: suggestion.amount,
            monthlyAmount: suggestion.monthlyAmount, occurrences: suggestion.occurrences,
            lastDate: suggestion.lastDate, nextExpectedDate: suggestion.nextExpectedDate
        )
    }

    func rejectRecurring(_ suggestion: RecurringSuggestionResponse) async throws {
        if let recurringWriteError { throw recurringWriteError }
        rejectedRecurringKeys.append(suggestion.seriesKey)
    }

    func deleteRecurring(id: UUID) async throws {
        if let recurringWriteError { throw recurringWriteError }
        deletedRecurringIDs.append(id)
    }
}
