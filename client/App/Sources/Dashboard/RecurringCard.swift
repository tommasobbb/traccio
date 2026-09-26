import SwiftUI
import TraccioCore

/// Panoramica's "Costi fissi" entry (ADR 0040): the monthly total of the
/// confirmed recurring series and, when there are any, how many detected
/// series await confirmation. Tapping opens `RecurringView`.
///
/// A `.flush` link card like `TransferSuggestionsLinkCard`. Accent dosage
/// ("dose, non tinta"): the leading tile and the "da confermare" line take
/// the accent only while something needs the user's attention; otherwise the
/// card is neutral. Renders nothing when there is neither a confirmed series
/// nor a suggestion, or when the fetch failed — an optional card never puts
/// an error on the dashboard.
///
/// Loads itself rather than through `DashboardViewModel`: the figure does not
/// depend on the selected period, so a period change must not re-fetch it.
struct RecurringCard: View {
    @State private var model = RecurringCardModel()
    @Environment(DataFreshness.self) private var freshness

    var body: some View {
        Group {
            if let overview = model.overview,
                !overview.series.isEmpty || overview.suggestionCount > 0
            {
                link(overview)
            }
        }
        .task(id: reloadKey) { await model.load() }
    }

    /// Re-fetch on a Ricorrenti write, and on anything that refreshes the
    /// dashboard (a sync or a transfer confirm can change which charges match).
    private var reloadKey: [Int] {
        [freshness.token(for: .dashboard), freshness.token(for: .recurring)]
    }

    private func link(_ overview: RecurringOverviewResponse) -> some View {
        let pending = overview.suggestionCount > 0
        return NavigationLink {
            RecurringView(onChanged: { freshness.markStale([.recurring]) })
        } label: {
            Card(elevation: .flush, contentPadding: 14) {
                HStack(spacing: Spacing.itemGap) {
                    Image(systemName: "repeat")
                        .font(.system(size: 16, weight: .semibold))
                        .foregroundStyle(pending ? Palette.accent : Palette.inkSecondary)
                        .frame(width: 34, height: 34)
                        .background(
                            pending ? Palette.accent.opacity(0.14) : Palette.neutralFill,
                            in: RoundedRectangle(cornerRadius: 10, style: .continuous)
                        )
                    VStack(alignment: .leading, spacing: 2) {
                        if overview.series.isEmpty {
                            Text("Spese ricorrenti")
                                .font(Typography.body.weight(.semibold))
                                .foregroundStyle(Palette.ink)
                        } else {
                            HStack(alignment: .firstTextBaseline, spacing: 4) {
                                AmountText(
                                    amount: overview.monthlyTotal,
                                    currencyCode: overview.currency,
                                    kind: .spending,
                                    font: Typography.compactFigure
                                )
                                Text("al mese in costi fissi")
                                    .font(Typography.caption)
                                    .foregroundStyle(Palette.inkSecondary)
                                    .lineLimit(1)
                            }
                        }
                        if pending {
                            Text(pendingLine(overview.suggestionCount))
                                .font(Typography.caption.weight(.semibold))
                                .foregroundStyle(Palette.accent)
                                .lineLimit(1)
                        }
                    }
                    Spacer(minLength: 8)
                    DisclosureChevron()
                }
            }
        }
        .buttonStyle(.pressable)
    }

    private func pendingLine(_ count: Int) -> String {
        count == 1 ? "1 da confermare" : "\(count) da confermare"
    }
}
