import SwiftUI
import TraccioCore

/// The Budget screen (ADR 0041) — each budgeted category's spending this
/// month against its cap. Reached from the "Altro" tab.
///
/// "Dose, non tinta" (`docs/design/tokens.md`): the bar is a thin neutral
/// track that only takes a colour — `Palette.warning`, never red, which the
/// tokens reserve for category iconography — once a budget is over. Amounts
/// stay ink. Tapping a row drills through to the category's movements for
/// the month in Movimenti, same as Panoramica's category rows.
struct BudgetsView: View {
    @Environment(DataFreshness.self) private var freshness
    @Environment(TransactionsDrillThrough.self) private var drillThrough
    @State private var model: BudgetsViewModel
    /// The open editor, if any. Plain view state set synchronously from the
    /// button or menu action — a sheet flag set after an `await` from a
    /// `Menu` does not reliably present.
    @State private var editor: BudgetEditorSheet.Mode?

    init(client: any APIClientProtocol = APIClient.current) {
        _model = State(wrappedValue: BudgetsViewModel(client: client))
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.cardGap) {
                monthStrip
                content
            }
            .padding(Spacing.gutter)
        }
        .screenChrome("Budget")
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button {
                    model.clearFailure()
                    editor = .create
                } label: {
                    Label("Nuovo budget", systemImage: "plus")
                }
                .disabled(model.content == nil)
            }
        }
        .sheet(item: $editor, onDismiss: model.clearFailure) { mode in
            BudgetEditorSheet(
                mode: mode,
                categories: model.content?.categories ?? [],
                budgetedCategoryIDs: model.content?.budgetedCategoryIDs ?? [],
                isSaving: model.isUpdating,
                failure: model.actionFailure,
                onSave: { categoryID, amount in
                    Task {
                        let saved: Bool
                        switch mode {
                        case .create:
                            saved = await model.create(categoryID: categoryID, amount: amount)
                        case .edit(let row):
                            saved = await model.setAmount(row.budget, amount: amount)
                        }
                        if saved { editor = nil }
                    }
                },
                onRemove: { budget in
                    Task { if await model.remove(budget) { editor = nil } }
                },
                onCancel: { editor = nil }
            )
        }
        .animation(.easeInOut(duration: 0.2), value: model.state.tag)
        // Spending changes with any write that bumps the dashboard (a
        // category confirm, an advance), so the screen keys on that scope.
        .task(id: freshness.token(for: .dashboard)) { await model.load() }
        .refreshable { await model.load() }
    }

    private var monthStrip: some View {
        HStack(spacing: Spacing.tightGap) {
            Button {
                Task { await model.goToPrevious() }
            } label: {
                Image(systemName: "chevron.left")
            }
            .accessibilityLabel("Mese precedente")

            Text(model.period.displayTitle)
                .font(Typography.cardTitle)
                .foregroundStyle(Palette.ink)
                .frame(maxWidth: .infinity)

            Button {
                Task { await model.goToNext() }
            } label: {
                Image(systemName: "chevron.right")
            }
            .accessibilityLabel("Mese successivo")
            .disabled(!model.canGoToNext)
        }
        .buttonStyle(.plain)
        .foregroundStyle(Palette.inkSecondary)
        .padding(.horizontal, 14)
        .padding(.vertical, 12)
        .background(Palette.card)
        .clipShape(RoundedRectangle(cornerRadius: Radius.row, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: Radius.row, style: .continuous)
                .strokeBorder(Palette.separatorSubtle, lineWidth: 1)
        )
    }

    @ViewBuilder
    private var content: some View {
        switch model.state {
        case .idle, .loading:
            ListSkeleton()
        case .loaded(let content) where content.overview.budgets.isEmpty:
            EmptyState(
                systemImage: "gauge.with.dots.needle.33percent",
                title: "Nessun budget",
                description:
                    "Fissa quanto vuoi spendere al mese in una categoria: qui vedi a che punto sei.",
                actionTitle: "Imposta un budget",
                action: {
                    model.clearFailure()
                    editor = .create
                }
            )
        case .loaded(let content):
            loaded(content)
        case .failed:
            EmptyState(
                systemImage: "wifi.slash",
                title: "Impossibile caricare i budget",
                description: "Verifica che il backend sia in esecuzione, poi riprova.",
                tone: .warning,
                actionTitle: "Riprova",
                action: { Task { await model.load() } }
            )
        }
    }

    private func loaded(_ content: BudgetsViewModel.Content) -> some View {
        VStack(alignment: .leading, spacing: Spacing.cardGap) {
            if model.actionFailure != nil, editor == nil {
                Banner(message: "Non è stato possibile completare l'azione. Riprova.")
            }
            Card {
                ForEach(Array(content.rows.enumerated()), id: \.element.id) { index, row in
                    if index > 0 { Divider().overlay(Palette.separator) }
                    BudgetRowView(
                        row: row,
                        isUpdating: model.isUpdating,
                        onDrillThrough: {
                            drillThrough.request(
                                model.drillThroughFilter(categoryID: row.budget.categoryID)
                            )
                        },
                        onEdit: {
                            model.clearFailure()
                            editor = .edit(row)
                        },
                        onRemove: { Task { await model.remove(row.budget) } }
                    )
                }
            }
            if !content.overview.excludedCurrencies.isEmpty {
                Text(
                    "Contano solo le spese in \(content.overview.currency): quelle in "
                        + content.overview.excludedCurrencies.joined(separator: ", ")
                        + " non sono incluse."
                )
                .font(Typography.caption)
                .foregroundStyle(Palette.inkTertiary)
                .padding(.horizontal, 4)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// One budget: category tile and name, "speso di budget", a thin bar, and
/// what is left (or by how much it is over). A "…" menu edits or removes it
/// (`RecurringSeriesRow`'s overflow idiom).
struct BudgetRowView: View {
    let row: BudgetRow
    let isUpdating: Bool
    let onDrillThrough: () -> Void
    let onEdit: () -> Void
    let onRemove: () -> Void

    var body: some View {
        HStack(spacing: Spacing.itemGap) {
            Button(action: onDrillThrough) { rowContent }
                .buttonStyle(.plain)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(accessibilityLabel)
                .accessibilityAddTraits(.isButton)
            Menu {
                Button(action: onEdit) {
                    Label("Modifica importo", systemImage: "pencil")
                }
                Button(role: .destructive, action: onRemove) {
                    Label("Rimuovi budget", systemImage: "minus.circle")
                }
            } label: {
                IconButtonLabel(systemImage: "ellipsis", isLoading: isUpdating)
                    .frame(width: 32, height: 32)
            }
            .disabled(isUpdating)
            .accessibilityLabel("Azioni budget")
        }
        .padding(.vertical, 6)
        .rowScrollTransition()
    }

    private var rowContent: some View {
        HStack(spacing: Spacing.itemGap) {
            IconTile(
                systemImage: (row.icon ?? .other).systemImageName, color: row.color, diameter: 28
            )
            VStack(alignment: .leading, spacing: 6) {
                HStack(alignment: .firstTextBaseline, spacing: Spacing.tightGap) {
                    VStack(alignment: .leading, spacing: 1) {
                        Text(row.name ?? "Categoria eliminata")
                            .font(Typography.body.weight(.semibold))
                            .foregroundStyle(Palette.ink)
                            .lineLimit(1)
                        if let parentName = row.parentName {
                            Text(parentName)
                                .font(Typography.caption)
                                .foregroundStyle(Palette.inkTertiary)
                                .lineLimit(1)
                        }
                    }
                    Spacer(minLength: 8)
                    Text(BudgetLabels.spentOfAmount(row.budget))
                        .font(Typography.caption.weight(.bold))
                        .foregroundStyle(Palette.ink)
                        .monospacedDigit()
                }
                ProgressBar(
                    fraction: row.fillFraction,
                    tint: row.budget.over ? Palette.warning : Palette.inkTertiary,
                    height: 4
                )
                Text(BudgetLabels.remaining(row.budget))
                    .font(Typography.caption)
                    .foregroundStyle(row.budget.over ? Palette.warningInk : Palette.inkSecondary)
            }
        }
        .contentShape(Rectangle())
    }

    private var accessibilityLabel: String {
        "\(row.name ?? "Categoria eliminata"), \(BudgetLabels.spentOfAmount(row.budget)), "
            + BudgetLabels.remaining(row.budget)
    }
}

/// Italian copy for a budget's figures — kept in the view layer
/// (`docs/engineering.md`).
enum BudgetLabels {
    /// "120 € di 300 €".
    static func spentOfAmount(_ budget: BudgetResponse) -> String {
        TraccioCore.formatMoney(amount: budget.spent, currencyCode: budget.currency) + " di "
            + TraccioCore.formatMoney(amount: budget.amount, currencyCode: budget.currency)
    }

    /// "Restano 180 €", or "Sforato di 30 €" once over.
    static func remaining(_ budget: BudgetResponse) -> String {
        let magnitude = TraccioCore.formatMoney(
            amount: abs(budget.remaining), currencyCode: budget.currency
        )
        return budget.over ? "Sforato di \(magnitude)" : "Restano \(magnitude)"
    }
}
