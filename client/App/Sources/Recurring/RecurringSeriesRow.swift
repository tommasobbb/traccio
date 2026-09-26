import SwiftUI
import TraccioCore

/// One confirmed series inside `RecurringView`'s "Confermate" card: name,
/// cadence and next date, the latest charge, and a "…" menu to stop tracking
/// it (`RuleRow`'s overflow idiom). A stopped or no-longer-found series is
/// dimmed, since it no longer counts towards the total.
struct RecurringSeriesRow: View {
    let series: RecurringSeriesResponse
    let isUpdating: Bool
    let onRemove: () -> Void

    var body: some View {
        HStack(spacing: Spacing.itemGap) {
            VStack(alignment: .leading, spacing: 2) {
                Text(series.displayName)
                    .font(Typography.body.weight(.semibold))
                    .foregroundStyle(Palette.ink)
                    .lineLimit(1)
                Text(statusLine)
                    .font(Typography.caption)
                    .foregroundStyle(Palette.inkSecondary)
                    .lineLimit(1)
            }
            Spacer(minLength: 8)
            if let amount = series.amount {
                VStack(alignment: .trailing, spacing: 2) {
                    AmountText(
                        amount: amount, currencyCode: series.currency,
                        kind: .spending, font: Typography.compactFigure
                    )
                    if let perMonth = RecurringLabels.perMonth(
                        series.monthlyAmount, cadence: series.cadence, currency: series.currency
                    ) {
                        Text(perMonth)
                            .font(Typography.caption)
                            .foregroundStyle(Palette.inkTertiary)
                    }
                }
            }
            Menu {
                Button(role: .destructive, action: onRemove) {
                    Label("Smetti di seguire", systemImage: "minus.circle")
                }
            } label: {
                IconButtonLabel(systemImage: "ellipsis", isLoading: isUpdating)
                    .frame(width: 32, height: 32)
            }
            .disabled(isUpdating)
            .accessibilityLabel("Azioni spesa ricorrente")
        }
        .padding(.vertical, 6)
        .opacity(series.status == .active ? 1 : 0.55)
        .rowScrollTransition()
    }

    private var statusLine: String {
        switch series.status {
        case .active:
            let next = RecurringLabels.day(series.nextExpectedDate).map { " · prossimo \($0)" } ?? ""
            return series.cadence.label + next
        case .stopped:
            let last = RecurringLabels.day(series.lastDate).map { " · ultimo \($0)" } ?? ""
            return "Ferma" + last
        case .notFound:
            return "Nessun addebito trovato"
        }
    }
}
