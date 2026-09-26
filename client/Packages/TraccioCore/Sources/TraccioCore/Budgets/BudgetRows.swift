import Foundation

/// One row of the Budget screen, as produced by `budgetRows(_:categories:)`.
///
/// Joins a `BudgetResponse` with its category's current name, colour, icon
/// and — for a child — its parent's name, so the view renders it directly.
/// Presentation *structure*, not copy: the Italian labels ("Restano…",
/// "Sforato di…") stay in the view layer (`docs/engineering.md`).
public struct BudgetRow: Sendable, Equatable, Identifiable {
    public let budget: BudgetResponse
    /// The category's name, or `nil` in the rare race where it was deleted
    /// after the overview was fetched.
    public let name: String?
    /// The parent category's name when the budget is on a child.
    public let parentName: String?
    public let color: PaletteColor
    public let icon: CategoryIcon?
    /// `spent / amount` clamped to `[0, 1]` — the bar's fill. A layout ratio
    /// between two backend integers, not a financial derivation.
    public let fillFraction: Double

    public var id: UUID { budget.id }

    public init(
        budget: BudgetResponse, name: String?, parentName: String?, color: PaletteColor,
        icon: CategoryIcon?, fillFraction: Double
    ) {
        self.budget = budget
        self.name = name
        self.parentName = parentName
        self.color = color
        self.icon = icon
        self.fillFraction = fillFraction
    }
}

extension TraccioCore {
    /// Join each budget with its category for display, keeping the backend's
    /// order (most used first).
    ///
    /// Parameters
    /// ----------
    /// budgets:
    ///     `GET /budgets`' list.
    /// categories:
    ///     `GET /categories`, for names, colours, icons and parents.
    ///
    /// Returns
    /// -------
    /// One row per budget; a budget whose category is missing still gets a
    /// row, with a `nil` name and the neutral colour.
    public static func budgetRows(
        _ budgets: [BudgetResponse], categories: [CategoryResponse]
    ) -> [BudgetRow] {
        let byID = Dictionary(categories.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
        return budgets.map { budget in
            let category = byID[budget.categoryID]
            let parent = category?.parentID.flatMap { byID[$0] }
            let fraction =
                budget.amount > 0 ? min(1, max(0, Double(budget.spent) / Double(budget.amount))) : 0
            return BudgetRow(
                budget: budget,
                name: category?.name,
                parentName: parent?.name,
                color: category?.color ?? .slate,
                icon: category?.icon,
                fillFraction: fraction
            )
        }
    }
}
