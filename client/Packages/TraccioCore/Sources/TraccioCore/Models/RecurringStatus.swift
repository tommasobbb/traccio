/// Whether a confirmed recurring series is still being charged (ADR 0040).
///
/// Mirrors the `RecurringStatus` schema in `docs/api/openapi.json`. Derived by
/// the backend on every read; only `.active` series count towards
/// `RecurringOverviewResponse.monthlyTotal`.
public enum RecurringStatus: String, Codable, Sendable, CaseIterable {
    /// Charged recently enough for its cadence.
    case active
    /// No charge for over 1.5 periods — probably cancelled.
    case stopped
    /// No transaction matches it any more.
    case notFound = "not_found"
}
