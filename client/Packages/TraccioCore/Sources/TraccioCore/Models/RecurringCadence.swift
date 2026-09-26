/// How often a recurring series repeats (ADR 0040).
///
/// Mirrors the `RecurringCadence` schema in `docs/api/openapi.json`. The raw
/// values match the wire format exactly, so an unknown value fails to decode
/// rather than being silently dropped — the same discipline as `TransferKind`.
public enum RecurringCadence: String, Codable, Sendable, CaseIterable {
    /// About every 7 days.
    case weekly
    /// About once a calendar month.
    case monthly
    /// About once a year.
    case yearly
}
