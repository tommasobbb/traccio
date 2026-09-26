import SwiftUI
import TraccioCore

/// The Ricorrenti screen (ADR 0040) — what the user pays on a rhythm: the
/// monthly fixed-cost total, series Traccio detected and wants confirmed, and
/// the confirmed ones with their next charge. Reached from `RecurringCard`
/// on Panoramica.
///
/// Built from the same components as `TransfersView` (one stable
/// `ScrollView` so `.refreshable` works in every state, `ListSkeleton`,
/// `EmptyState`, `Banner`, haptics).
struct RecurringView: View {
    @State private var model: RecurringViewModel

    /// Create the screen.
    ///
    /// Parameters
    /// ----------
    /// client:
    ///     The API client to reach the backend through.
    /// onChanged:
    ///     Called after a successful confirm, ignore or remove, so the caller
    ///     can bump `DataFreshness.Scope.recurring`.
    init(client: any APIClientProtocol = APIClient.current, onChanged: @escaping () -> Void = {}) {
        _model = State(wrappedValue: RecurringViewModel(client: client, onChanged: onChanged))
    }

    var body: some View {
        ScrollView {
            content
                .padding(Spacing.gutter)
        }
        .screenChrome("Ricorrenti")
        .sensoryFeedback(.success, trigger: model.successTick)
        .sensoryFeedback(.error, trigger: model.actionFailure)
        .animation(.easeInOut(duration: 0.2), value: model.state.tag)
        .task { await model.load() }
        .refreshable { await model.load() }
    }

    @ViewBuilder
    private var content: some View {
        switch model.state {
        case .idle, .loading:
            ListSkeleton()
        case .loaded(let content)
        where content.overview.series.isEmpty && content.suggestions.isEmpty:
            EmptyState(
                systemImage: "repeat",
                title: "Nessuna spesa ricorrente",
                description:
                    "Quando un addebito si ripete ogni settimana, mese o anno, Traccio te lo propone qui."
            )
        case .loaded(let content):
            loaded(content)
        case .failed:
            EmptyState(
                systemImage: "wifi.slash",
                title: "Impossibile caricare le spese ricorrenti",
                description: "Verifica che il backend sia in esecuzione, poi riprova.",
                tone: .warning,
                actionTitle: "Riprova",
                action: { Task { await model.load() } }
            )
        }
    }

    private func loaded(_ content: RecurringViewModel.Content) -> some View {
        VStack(alignment: .leading, spacing: Spacing.cardGap) {
            if model.actionFailure != nil {
                Banner(message: "Non è stato possibile completare l'azione. Riprova.")
            }
            totalCard(content.overview)
            if !content.suggestions.isEmpty {
                sectionHeader("Da confermare")
                ForEach(content.suggestions) { suggestion in
                    RecurringSuggestionCard(
                        suggestion: suggestion,
                        isUpdating: model.isUpdating,
                        onConfirm: { Task { await model.confirm(suggestion) } },
                        onReject: { Task { await model.reject(suggestion) } }
                    )
                }
            }
            if !content.overview.series.isEmpty {
                sectionHeader("Confermate")
                Card {
                    ForEach(Array(content.overview.series.enumerated()), id: \.element.id) {
                        index, series in
                        if index > 0 { Divider().overlay(Palette.separator) }
                        RecurringSeriesRow(
                            series: series,
                            isUpdating: model.isUpdating,
                            onRemove: { Task { await model.remove(series) } }
                        )
                    }
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func totalCard(_ overview: RecurringOverviewResponse) -> some View {
        Card {
            EyebrowLabel(text: "Costi fissi al mese")
            AmountText(
                amount: overview.monthlyTotal, currencyCode: overview.currency, kind: .spending
            )
            .contentTransition(.numericText())
            if let caption = totalCaption(overview) {
                Text(caption)
                    .font(Typography.caption)
                    .foregroundStyle(Palette.inkTertiary)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// "3 spese attive", plus a note when some series are in another
    /// currency and so are not in the total.
    private func totalCaption(_ overview: RecurringOverviewResponse) -> String? {
        let active = overview.series.filter { $0.status == .active }
        guard !active.isEmpty else { return nil }
        var caption = active.count == 1 ? "1 spesa attiva" : "\(active.count) spese attive"
        if active.contains(where: { $0.currency != overview.currency }) {
            caption += " · quelle in altre valute non sono sommate"
        }
        return caption
    }

    private func sectionHeader(_ title: String) -> some View {
        EyebrowLabel(text: title, color: Palette.ink)
            .padding(.top, 4)
            .padding(.leading, 4)
    }
}
