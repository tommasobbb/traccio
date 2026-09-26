import SwiftUI
import TraccioCore

/// "Nuovo budget" / "Modifica budget" — pick a category (create only) and
/// type the monthly cap.
///
/// The category list is the two-level tree `CategoryPickerSheet` draws
/// (`TraccioCore.categoryTree`); a category that already has a budget stays
/// visible but disabled, tagged "Già impostato", so the tree keeps its shape.
struct BudgetEditorSheet: View {
    /// What the sheet is editing. `Identifiable` so it can drive
    /// `.sheet(item:)` directly.
    enum Mode: Identifiable {
        case create
        case edit(BudgetRow)

        var id: String {
            switch self {
            case .create: "create"
            case .edit(let row): row.id.uuidString
            }
        }
    }

    let mode: Mode
    let categories: [CategoryResponse]
    let budgetedCategoryIDs: Set<UUID>
    var isSaving: Bool
    var failure: BudgetsViewModel.ActionFailure?
    /// Called with the category and the cap in minor units.
    let onSave: (UUID, Int) -> Void
    let onRemove: (BudgetResponse) -> Void
    let onCancel: () -> Void

    @State private var selectedCategoryID: UUID?
    @State private var amountText = ""

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: Spacing.cardGap) {
                    if let failureMessage {
                        Banner(message: failureMessage)
                    }
                    amountCard
                    switch mode {
                    case .create:
                        categoryPicker
                    case .edit(let row):
                        removeButton(row.budget)
                    }
                }
                .padding(Spacing.gutter)
            }
            .sheetChrome(title)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Annulla", action: onCancel)
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Salva", action: submit)
                        .disabled(isSaving || categoryID == nil || parsedAmount == nil)
                }
            }
        }
        .onAppear(perform: prefill)
    }

    private var title: String {
        switch mode {
        case .create: "Nuovo budget"
        case .edit(let row): row.name ?? "Modifica budget"
        }
    }

    private var failureMessage: String? {
        switch failure {
        case .alreadyBudgeted: "Questa categoria ha già un budget."
        case .generic: "Non è stato possibile salvare. Riprova."
        case nil: nil
        }
    }

    private var amountCard: some View {
        Card {
            #if os(iOS)
                LabeledField(
                    eyebrow: "Importo al mese", placeholder: "0,00", text: $amountText,
                    keyboardType: .decimalPad
                )
            #else
                LabeledField(eyebrow: "Importo al mese", placeholder: "0,00", text: $amountText)
            #endif
        }
    }

    private var categoryPicker: some View {
        VStack(alignment: .leading, spacing: Spacing.tightGap) {
            EyebrowLabel(text: "Categoria")
            if categories.isEmpty {
                Text("Crea prima una categoria da Altro ▸ Categorie e regole.")
                    .font(Typography.caption)
                    .foregroundStyle(Palette.inkSecondary)
            } else {
                OptionListCard {
                    let tree = TraccioCore.categoryTree(categories)
                    ForEach(tree) { node in
                        if node.id != tree.first?.id {
                            Divider().overlay(Palette.separator)
                        }
                        categoryRow(node.category, indented: false)
                        ForEach(node.children) { child in
                            Divider().overlay(Palette.separatorSubtle).padding(.leading, 16)
                            categoryRow(child, indented: true)
                        }
                    }
                }
            }
        }
    }

    private func categoryRow(_ category: CategoryResponse, indented: Bool) -> some View {
        let alreadyBudgeted = budgetedCategoryIDs.contains(category.id)
        return OptionRow(
            title: alreadyBudgeted ? "\(category.name) · già impostato" : category.name,
            icon: ((category.icon ?? .other).systemImageName, category.color),
            isSelected: selectedCategoryID == category.id,
            indented: indented,
            action: { selectedCategoryID = category.id }
        )
        .disabled(alreadyBudgeted || isSaving)
        .opacity(alreadyBudgeted ? 0.45 : 1)
    }

    private func removeButton(_ budget: BudgetResponse) -> some View {
        Button(role: .destructive) {
            onRemove(budget)
        } label: {
            Text("Rimuovi budget")
                .font(Typography.body.weight(.semibold))
                .frame(maxWidth: .infinity)
                .padding(.vertical, 10)
        }
        .buttonStyle(.plain)
        .foregroundStyle(Palette.inkSecondary)
        .disabled(isSaving)
    }

    private var categoryID: UUID? {
        switch mode {
        case .create: selectedCategoryID
        case .edit(let row): row.budget.categoryID
        }
    }

    private var parsedAmount: Int? {
        TraccioCore.parseMoneyInput(amountText).flatMap { $0 > 0 ? $0 : nil }
    }

    /// Edit mode starts from the current cap, formatted the way
    /// `parseMoneyInput` reads it back ("300,00").
    private func prefill() {
        guard case .edit(let row) = mode, amountText.isEmpty else { return }
        let amount = row.budget.amount
        amountText = String(format: "%d,%02d", amount / 100, amount % 100)
    }

    private func submit() {
        guard let categoryID, let amount = parsedAmount else { return }
        onSave(categoryID, amount)
    }
}
