import Foundation
import Testing
import TraccioCore

@testable import Traccio

/// Tests for `RecurringViewModel` and `RecurringCardModel` against
/// `FakeAPIClient`. Fixtures are synthetic (`docs/engineering.md`).
@MainActor
struct RecurringViewModelTests {
    private struct Boom: Error {}

    private static let suggestion = RecurringSuggestionResponse(
        seriesKey: "test streaming srl", currency: "EUR", cadence: .monthly,
        displayName: "Test Streaming Srl", amount: 999, typicalAmount: 999, monthlyAmount: 999,
        occurrences: 3, lastDate: CalendarDate(year: 2026, month: 6, day: 15),
        nextExpectedDate: CalendarDate(year: 2026, month: 7, day: 15)
    )

    private static let series = RecurringSeriesResponse(
        id: UUID(uuidString: "33333333-3333-3333-3333-333333333333")!,
        displayName: "Test Gym", cadence: .monthly, currency: "EUR", status: .active,
        amount: 3000, monthlyAmount: 3000, occurrences: 4,
        lastDate: CalendarDate(year: 2026, month: 6, day: 1),
        nextExpectedDate: CalendarDate(year: 2026, month: 7, day: 1)
    )

    private static let overview = RecurringOverviewResponse(
        series: [series], monthlyTotal: 3000, currency: "EUR", suggestionCount: 1
    )

    private func makeClient() async -> FakeAPIClient {
        let client = FakeAPIClient()
        await client.setRecurringOverview(Self.overview)
        await client.setRecurringSuggestions([Self.suggestion])
        return client
    }

    @Test func loadPublishesOverviewAndSuggestions() async {
        let model = RecurringViewModel(client: await makeClient())

        await model.load()

        #expect(
            model.state == .loaded(.init(overview: Self.overview, suggestions: [Self.suggestion]))
        )
    }

    @Test func loadFailureIsSurfaced() async {
        let client = await makeClient()
        await client.setRecurringOverviewError(Boom())
        let model = RecurringViewModel(client: client)

        await model.load()

        #expect(model.state == .failed)
    }

    @Test func confirmWritesRefetchesAndNotifies() async {
        let client = await makeClient()
        var changes = 0
        let model = RecurringViewModel(client: client, onChanged: { changes += 1 })
        await model.load()

        await model.confirm(Self.suggestion)

        #expect(await client.confirmedRecurringKeys == ["test streaming srl"])
        #expect(await client.recurringOverviewFetchCount == 2)
        #expect(changes == 1)
        #expect(model.successTick == 1)
        #expect(model.actionFailure == nil)
    }

    @Test func rejectAndRemoveHitTheirEndpoints() async {
        let client = await makeClient()
        let model = RecurringViewModel(client: client)
        await model.load()

        await model.reject(Self.suggestion)
        await model.remove(Self.series)

        #expect(await client.rejectedRecurringKeys == ["test streaming srl"])
        #expect(await client.deletedRecurringIDs == [Self.series.id])
        #expect(model.successTick == 0)
    }

    @Test func aFailedWriteKeepsTheScreenAndDoesNotNotify() async {
        let client = await makeClient()
        var changes = 0
        let model = RecurringViewModel(client: client, onChanged: { changes += 1 })
        await model.load()
        await client.setRecurringWriteError(Boom())

        await model.confirm(Self.suggestion)

        #expect(model.actionFailure == .generic)
        #expect(changes == 0)
        #expect(await client.recurringOverviewFetchCount == 1)
        #expect(
            model.state == .loaded(.init(overview: Self.overview, suggestions: [Self.suggestion]))
        )
    }

    @Test func cardModelHidesOnFailure() async {
        let client = await makeClient()
        let model = RecurringCardModel(client: client)
        await model.load()
        #expect(model.overview == Self.overview)

        await client.setRecurringOverviewError(Boom())
        await model.load()

        #expect(model.overview == nil)
    }
}
