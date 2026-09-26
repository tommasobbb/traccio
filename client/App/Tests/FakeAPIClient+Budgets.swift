import Foundation
import TraccioCore

/// `BudgetsAPI` stub, mirroring `APIClient+Budgets.swift`.
extension FakeAPIClient {
    func setBudgetOverview(_ overview: BudgetOverviewResponse) {
        budgetOverviewToReturn = overview
    }

    func setBudgetOverviewError(_ error: Error?) {
        budgetOverviewError = error
    }

    func setBudgetWriteError(_ error: Error?) {
        budgetWriteError = error
    }

    func budgetOverview(start: Date, end: Date) async throws -> BudgetOverviewResponse {
        budgetOverviewRequests.append((start, end))
        if let budgetOverviewError { throw budgetOverviewError }
        return budgetOverviewToReturn
    }

    func createBudget(categoryID: UUID, amount: Int) async throws -> BudgetResponse {
        if let budgetWriteError { throw budgetWriteError }
        createdBudgets.append((categoryID, amount))
        return BudgetResponse(
            id: UUID(), categoryID: categoryID, amount: amount, currency: "EUR", spent: 0,
            remaining: amount, over: false
        )
    }

    func setBudgetAmount(id: UUID, amount: Int) async throws -> BudgetResponse {
        if let budgetWriteError { throw budgetWriteError }
        budgetAmountUpdates.append((id, amount))
        return BudgetResponse(
            id: id, categoryID: UUID(), amount: amount, currency: "EUR", spent: 0,
            remaining: amount, over: false
        )
    }

    func deleteBudget(id: UUID) async throws {
        if let budgetWriteError { throw budgetWriteError }
        deletedBudgetIDs.append(id)
    }
}
