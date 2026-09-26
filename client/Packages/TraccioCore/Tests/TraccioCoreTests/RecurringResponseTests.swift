import Foundation
import Testing

@testable import TraccioCore

/// Decoding/encoding tests for the recurring-series payloads (ADR 0040).
///
/// Fixtures are synthetic (`docs/engineering.md`). They pin the wire
/// contract, including the negative cases `docs/engineering.md` requires.
struct RecurringResponseTests {
    private static let suggestionJSON = #"""
        {
          "series_key": "test streaming srl",
          "currency": "EUR",
          "cadence": "monthly",
          "display_name": "Test Streaming Srl",
          "amount": 999,
          "typical_amount": 999,
          "monthly_amount": 999,
          "occurrences": 3,
          "last_date": "2026-06-15",
          "next_expected_date": "2026-07-15",
          "category_id": null,
          "transaction_ids": ["00000000-0000-0000-0000-000000000001"]
        }
        """#

    private static let overviewJSON = #"""
        {
          "series": [
            {
              "id": "00000000-0000-0000-0000-0000000000aa",
              "display_name": "Test Gym",
              "cadence": "weekly",
              "currency": "EUR",
              "status": "not_found",
              "amount": null,
              "monthly_amount": 0,
              "occurrences": 0,
              "last_date": null,
              "next_expected_date": null,
              "category_id": null
            }
          ],
          "monthly_total": 0,
          "currency": "EUR",
          "suggestion_count": 2
        }
        """#

    @Test func decodesASuggestion() throws {
        let suggestion = try TraccioCore.jsonDecoder().decode(
            RecurringSuggestionResponse.self, from: Data(Self.suggestionJSON.utf8)
        )
        #expect(suggestion.seriesKey == "test streaming srl")
        #expect(suggestion.cadence == .monthly)
        #expect(suggestion.amount == 999)
        #expect(suggestion.lastDate == CalendarDate(year: 2026, month: 6, day: 15))
        #expect(suggestion.nextExpectedDate == CalendarDate(year: 2026, month: 7, day: 15))
        #expect(suggestion.categoryID == nil)
        #expect(suggestion.transactionIDs.count == 1)
    }

    @Test func decodesAnOverviewWithANotFoundSeries() throws {
        let overview = try TraccioCore.jsonDecoder().decode(
            RecurringOverviewResponse.self, from: Data(Self.overviewJSON.utf8)
        )
        #expect(overview.suggestionCount == 2)
        #expect(overview.series.first?.status == .notFound)
        #expect(overview.series.first?.cadence == .weekly)
        #expect(overview.series.first?.amount == nil)
        #expect(overview.series.first?.lastDate == nil)
    }

    @Test func rejectsAnUnknownCadence() {
        let json = Self.suggestionJSON.replacingOccurrences(of: "\"monthly\"", with: "\"daily\"")
        #expect(throws: DecodingError.self) {
            try TraccioCore.jsonDecoder().decode(RecurringSuggestionResponse.self, from: Data(json.utf8))
        }
    }

    @Test func rejectsAnUnknownStatus() {
        let json = Self.overviewJSON.replacingOccurrences(of: "\"not_found\"", with: "\"paused\"")
        #expect(throws: DecodingError.self) {
            try TraccioCore.jsonDecoder().decode(RecurringOverviewResponse.self, from: Data(json.utf8))
        }
    }

    @Test func rejectsAMissingMonthlyTotal() {
        let json = Self.overviewJSON.replacingOccurrences(of: "\"monthly_total\": 0,", with: "")
        #expect(throws: DecodingError.self) {
            try TraccioCore.jsonDecoder().decode(RecurringOverviewResponse.self, from: Data(json.utf8))
        }
    }

    @Test func requestEchoesTheSuggestionIdentity() throws {
        let suggestion = try TraccioCore.jsonDecoder().decode(
            RecurringSuggestionResponse.self, from: Data(Self.suggestionJSON.utf8)
        )
        let data = try JSONEncoder().encode(RecurringSeriesRequest(suggestion))
        let object = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        #expect(object["series_key"] as? String == "test streaming srl")
        #expect(object["currency"] as? String == "EUR")
        #expect(object["typical_amount"] as? Int == 999)
        #expect(object.count == 3)
    }
}
