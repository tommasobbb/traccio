import SwiftUI
import TraccioCore

/// One detected series on `RecurringView`: who, how much, how often, and
/// `Conferma`/`Ignora` — the same shape and components as
/// `TransferSuggestionCard`.
struct RecurringSuggestionCard: View {
    let suggestion: RecurringSuggestionResponse
    let isUpdating: Bool
    let onConfirm: () -> Void
    let onReject: () -> Void

    var body: some View {
        Card {
            EyebrowLabel(text: "Sembra ricorrente")
            HStack(alignment: .firstTextBaseline) {
                Text(suggestion.displayName)
                    .font(Typography.body.weight(.semibold))
                    .foregroundStyle(Palette.ink)
                    .lineLimit(2)
                Spacer(minLength: 8)
                AmountText(
                    amount: suggestion.amount, currencyCode: suggestion.currency,
                    kind: .spending, font: Typography.compactFigure
                )
            }
            Text(detailLine)
                .font(Typography.caption)
                .foregroundStyle(Palette.inkSecondary)
            actions
        }
    }

    private var detailLine: String {
        var parts = [suggestion.cadence.label, RecurringLabels.occurrences(suggestion.occurrences)]
        if let next = RecurringLabels.day(suggestion.nextExpectedDate) {
            parts.append("prossimo \(next)")
        }
        return parts.joined(separator: " · ")
    }

    private var actions: some View {
        HStack(spacing: 10) {
            PillButton(title: "Conferma", isLoading: isUpdating, action: onConfirm)
            Button(action: onReject) {
                Text("Ignora")
                    .font(Typography.eyebrow)
                    .foregroundStyle(Palette.inkSecondary)
                    .padding(.horizontal, 14)
                    .padding(.vertical, 8)
                    .background(Palette.neutralFill)
                    .clipShape(Capsule())
            }
            .buttonStyle(.plain)
            .disabled(isUpdating)
        }
    }
}
