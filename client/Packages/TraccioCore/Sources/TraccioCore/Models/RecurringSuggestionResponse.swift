import Foundation

/// A detected recurring series the user may confirm or ignore (ADR 0040), as
/// returned by `GET /recurring/suggestions`.
///
/// Mirrors the `RecurringSuggestionResponse` schema in
/// `docs/api/openapi.json`. Every amount is a **positive** magnitude in minor
/// units — what the charge costs — unlike `TransactionResponse.amount`.
public struct RecurringSuggestionResponse: Codable, Sendable, Equatable, Identifiable {
    /// Normalized counterparty key; echoed back to confirm or ignore.
    public let seriesKey: String
    /// ISO 4217 code of the charges.
    public let currency: String
    /// The detected rhythm.
    public let cadence: RecurringCadence
    /// Label to show.
    public let displayName: String
    /// Latest charge.
    public let amount: Int
    /// Median charge; echoed back to confirm or ignore.
    public let typicalAmount: Int
    /// `amount` expressed per month.
    public let monthlyAmount: Int
    /// How many transactions form the series.
    public let occurrences: Int
    /// Date of the latest charge.
    public let lastDate: CalendarDate
    /// When the next charge is due.
    public let nextExpectedDate: CalendarDate
    /// The latest charge's effective category, if any.
    public let categoryID: UUID?
    /// The charges forming the series, oldest first.
    public let transactionIDs: [UUID]

    /// Key, currency and typical amount together identify a suggestion.
    public var id: String { "\(seriesKey)|\(currency)|\(typicalAmount)" }

    private enum CodingKeys: String, CodingKey {
        case seriesKey = "series_key"
        case currency
        case cadence
        case displayName = "display_name"
        case amount
        case typicalAmount = "typical_amount"
        case monthlyAmount = "monthly_amount"
        case occurrences
        case lastDate = "last_date"
        case nextExpectedDate = "next_expected_date"
        case categoryID = "category_id"
        case transactionIDs = "transaction_ids"
    }

    public init(
        seriesKey: String, currency: String, cadence: RecurringCadence, displayName: String,
        amount: Int, typicalAmount: Int, monthlyAmount: Int, occurrences: Int,
        lastDate: CalendarDate, nextExpectedDate: CalendarDate, categoryID: UUID? = nil,
        transactionIDs: [UUID] = []
    ) {
        self.seriesKey = seriesKey
        self.currency = currency
        self.cadence = cadence
        self.displayName = displayName
        self.amount = amount
        self.typicalAmount = typicalAmount
        self.monthlyAmount = monthlyAmount
        self.occurrences = occurrences
        self.lastDate = lastDate
        self.nextExpectedDate = nextExpectedDate
        self.categoryID = categoryID
        self.transactionIDs = transactionIDs
    }
}

/// Envelope for the `GET /recurring/suggestions` list.
///
/// Mirrors the `RecurringSuggestionsResponse` schema in `docs/api/openapi.json`.
public struct RecurringSuggestionsResponse: Codable, Sendable {
    /// Detected series, most expensive per month first.
    public let suggestions: [RecurringSuggestionResponse]

    public init(suggestions: [RecurringSuggestionResponse]) {
        self.suggestions = suggestions
    }
}
