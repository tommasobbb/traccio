import Foundation

/// A confirmed recurring series with its state derived at read time (ADR
/// 0040), as returned inside `GET /recurring` and by `POST /recurring/confirm`.
///
/// Mirrors the `RecurringSeriesResponse` schema in `docs/api/openapi.json`.
/// Amounts are positive magnitudes in minor units.
public struct RecurringSeriesResponse: Codable, Sendable, Equatable, Identifiable {
    /// Stable identifier; `DELETE /recurring/{id}` removes it.
    public let id: UUID
    /// Label to show.
    public let displayName: String
    /// Weekly, monthly or yearly.
    public let cadence: RecurringCadence
    /// ISO 4217 code of the charges.
    public let currency: String
    /// Only `.active` counts towards the monthly total.
    public let status: RecurringStatus
    /// Latest charge; `nil` when `.notFound`.
    public let amount: Int?
    /// `amount` per month; `0` when `.notFound`.
    public let monthlyAmount: Int
    /// How many transactions currently match.
    public let occurrences: Int
    /// Date of the latest charge.
    public let lastDate: CalendarDate?
    /// When the next charge is due; set only while `.active`.
    public let nextExpectedDate: CalendarDate?
    /// The latest charge's effective category, if any.
    public let categoryID: UUID?

    private enum CodingKeys: String, CodingKey {
        case id
        case displayName = "display_name"
        case cadence
        case currency
        case status
        case amount
        case monthlyAmount = "monthly_amount"
        case occurrences
        case lastDate = "last_date"
        case nextExpectedDate = "next_expected_date"
        case categoryID = "category_id"
    }

    public init(
        id: UUID, displayName: String, cadence: RecurringCadence, currency: String,
        status: RecurringStatus, amount: Int?, monthlyAmount: Int, occurrences: Int,
        lastDate: CalendarDate?, nextExpectedDate: CalendarDate?, categoryID: UUID? = nil
    ) {
        self.id = id
        self.displayName = displayName
        self.cadence = cadence
        self.currency = currency
        self.status = status
        self.amount = amount
        self.monthlyAmount = monthlyAmount
        self.occurrences = occurrences
        self.lastDate = lastDate
        self.nextExpectedDate = nextExpectedDate
        self.categoryID = categoryID
    }
}

/// Everything the Ricorrenti card and screen need, as returned by
/// `GET /recurring`.
///
/// Mirrors the `RecurringOverviewResponse` schema in `docs/api/openapi.json`.
public struct RecurringOverviewResponse: Codable, Sendable, Equatable {
    /// Confirmed series: active first by monthly cost, then stopped, then not
    /// found.
    public let series: [RecurringSeriesResponse]
    /// Monthly cost of the active series in `currency`, positive minor units.
    /// Series in other currencies are listed but not summed.
    public let monthlyTotal: Int
    /// The base currency `monthlyTotal` is in.
    public let currency: String
    /// How many detected series await confirmation.
    public let suggestionCount: Int

    private enum CodingKeys: String, CodingKey {
        case series
        case monthlyTotal = "monthly_total"
        case currency
        case suggestionCount = "suggestion_count"
    }

    public init(
        series: [RecurringSeriesResponse], monthlyTotal: Int, currency: String,
        suggestionCount: Int
    ) {
        self.series = series
        self.monthlyTotal = monthlyTotal
        self.currency = currency
        self.suggestionCount = suggestionCount
    }
}
