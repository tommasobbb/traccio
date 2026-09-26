import Foundation
import TraccioCore

// Italian presentation strings for the recurring-series screens (ADR 0040).
// Labels only — every figure and date they wrap comes from the backend.

extension RecurringCadence {
    /// "Mensile", "Settimanale", "Annuale".
    var label: String {
        switch self {
        case .weekly: "Settimanale"
        case .monthly: "Mensile"
        case .yearly: "Annuale"
        }
    }
}

enum RecurringLabels {
    /// "15 luglio", or `nil` if the date can't be built.
    static func day(_ date: CalendarDate?) -> String? {
        date?.date().map { TraccioCore.formatDate($0, style: .dayMonth) }
    }

    /// "3 addebiti" / "1 addebito".
    static func occurrences(_ count: Int) -> String {
        count == 1 ? "1 addebito" : "\(count) addebiti"
    }

    /// The per-month figure shown next to a non-monthly charge, e.g.
    /// "≈ 4,33 € al mese"; `nil` for a monthly one (it would repeat the amount).
    static func perMonth(_ monthlyAmount: Int, cadence: RecurringCadence, currency: String)
        -> String?
    {
        guard cadence != .monthly else { return nil }
        return "≈ \(TraccioCore.formatMoney(amount: monthlyAmount, currencyCode: currency)) al mese"
    }
}
