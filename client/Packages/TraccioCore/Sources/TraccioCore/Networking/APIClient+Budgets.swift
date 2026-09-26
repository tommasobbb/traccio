import Foundation

/// Category-budget endpoints (ADR 0041) — one slice of `APIClientProtocol`.
public protocol BudgetsAPI: Sendable {
    func budgetOverview(start: Date, end: Date) async throws -> BudgetOverviewResponse
    func createBudget(categoryID: UUID, amount: Int) async throws -> BudgetResponse
    func setBudgetAmount(id: UUID, amount: Int) async throws -> BudgetResponse
    func deleteBudget(id: UUID) async throws
}

extension APIClient: BudgetsAPI {
    /// Every budget measured against `[start, end)`.
    ///
    /// Mirrors `GET /budgets`. The bounds are the device's local month, sent
    /// as UTC instants the same way `dashboardSummary` sends its period, so
    /// "spent" matches Panoramica's figure for the same month.
    public func budgetOverview(start: Date, end: Date) async throws -> BudgetOverviewResponse {
        try await get(
            "budgets",
            query: [
                URLQueryItem(name: "start", value: TraccioCore.iso8601String(from: start)),
                URLQueryItem(name: "end", value: TraccioCore.iso8601String(from: end)),
            ]
        )
    }

    /// Budget a category. Mirrors `POST /budgets`: `409` if it already has one.
    public func createBudget(categoryID: UUID, amount: Int) async throws -> BudgetResponse {
        try await post(
            "budgets", body: BudgetCreateRequest(categoryID: categoryID, amount: amount)
        )
    }

    /// Change a budget's monthly cap. Mirrors `POST /budgets/{id}/amount`.
    public func setBudgetAmount(id: UUID, amount: Int) async throws -> BudgetResponse {
        try await post("budgets/\(id.uuidString)/amount", body: BudgetAmountRequest(amount: amount))
    }

    /// Stop budgeting a category. Mirrors `DELETE /budgets/{id}`, `204`.
    public func deleteBudget(id: UUID) async throws {
        try await delete("budgets/\(id.uuidString)")
    }
}
