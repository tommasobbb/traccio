/// Body for `POST /recurring/confirm` and `POST /recurring/reject`.
///
/// Mirrors the `RecurringSeriesRequest` schema in `docs/api/openapi.json`:
/// the suggestion's own identifying fields, echoed back.
public struct RecurringSeriesRequest: Encodable, Sendable {
    /// The suggestion's `seriesKey`.
    public let seriesKey: String
    /// The suggestion's `currency`.
    public let currency: String
    /// The suggestion's `typicalAmount`.
    public let typicalAmount: Int

    private enum CodingKeys: String, CodingKey {
        case seriesKey = "series_key"
        case currency
        case typicalAmount = "typical_amount"
    }

    public init(_ suggestion: RecurringSuggestionResponse) {
        self.seriesKey = suggestion.seriesKey
        self.currency = suggestion.currency
        self.typicalAmount = suggestion.typicalAmount
    }
}
