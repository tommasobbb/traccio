import Foundation

/// One category budget measured against the requested period (ADR 0041), as
/// returned inside `GET /budgets` and by the budget writes.
///
/// Mirrors the `BudgetResponse` schema in `docs/api/openapi.json`. `amount`
/// and `spent` are positive magnitudes in minor units; `remaining` is the one
/// signed figure, negative once over budget.
public struct BudgetResponse: Codable, Sendable, Equatable, Identifiable {
    /// Stable identifier; the budget writes address it.
    public let id: UUID
    /// The budgeted category, root or child.
    public let categoryID: UUID
    /// The monthly cap.
    public let amount: Int
    /// ISO 4217 code of every figure.
    public let currency: String
    /// Spending in the period — a root's rollup, a child's own. `0` on a
    /// write's response, which measures no period.
    public let spent: Int
    /// `amount - spent`; negative once over.
    public let remaining: Int
    /// Whether `spent` exceeds `amount`.
    public let over: Bool

    private enum CodingKeys: String, CodingKey {
        case id
        case categoryID = "category_id"
        case amount
        case currency
        case spent
        case remaining
        case over
    }

    public init(
        id: UUID, categoryID: UUID, amount: Int, currency: String, spent: Int, remaining: Int,
        over: Bool
    ) {
        self.id = id
        self.categoryID = categoryID
        self.amount = amount
        self.currency = currency
        self.spent = spent
        self.remaining = remaining
        self.over = over
    }
}

/// Every budget against one period, as returned by `GET /budgets`.
///
/// Mirrors the `BudgetOverviewResponse` schema in `docs/api/openapi.json`.
public struct BudgetOverviewResponse: Codable, Sendable, Equatable {
    /// The base currency budgets and spending are in.
    public let currency: String
    /// Most used first.
    public let budgets: [BudgetResponse]
    /// Other currencies with spending in the period, not counted.
    public let excludedCurrencies: [String]

    private enum CodingKeys: String, CodingKey {
        case currency
        case budgets
        case excludedCurrencies = "excluded_currencies"
    }

    public init(currency: String, budgets: [BudgetResponse], excludedCurrencies: [String]) {
        self.currency = currency
        self.budgets = budgets
        self.excludedCurrencies = excludedCurrencies
    }
}

/// `POST /budgets` body. Mirrors `BudgetCreateRequest`.
public struct BudgetCreateRequest: Encodable, Sendable {
    public let categoryID: UUID
    /// Positive minor units.
    public let amount: Int

    private enum CodingKeys: String, CodingKey {
        case categoryID = "category_id"
        case amount
    }

    public init(categoryID: UUID, amount: Int) {
        self.categoryID = categoryID
        self.amount = amount
    }
}

/// `POST /budgets/{id}/amount` body. Mirrors `BudgetAmountRequest`.
public struct BudgetAmountRequest: Encodable, Sendable {
    /// Positive minor units.
    public let amount: Int

    public init(amount: Int) {
        self.amount = amount
    }
}
