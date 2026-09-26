import Foundation
import Testing
import TraccioCore

@testable import Traccio

/// Tests for `BudgetsViewModel` against `FakeAPIClient`. Fixtures are
/// synthetic (`docs/engineering.md`).
@MainActor
struct BudgetsViewModelTests {
    private struct Boom: Error {}

    private static let categoryID = UUID(uuidString: "44444444-4444-4444-4444-444444444444")!

    private static let category = CategoryResponse(
        id: categoryID, name: "Test Food", parentID: nil, color: .orange, icon: .groceries,
        createdAt: Date(timeIntervalSince1970: 0)
    )

    private static let budget = BudgetResponse(
        id: UUID(uuidString: "55555555-5555-5555-5555-555555555555")!,
        categoryID: categoryID, amount: 30000, currency: "EUR", spent: 12000, remaining: 18000,
        over: false
    )

    private static let overview = BudgetOverviewResponse(
        currency: "EUR", budgets: [budget], excludedCurrencies: []
    )

    /// 15 September 2026, local time.
    private static let september: Date = {
        var components = DateComponents(year: 2026, month: 9, day: 15)
        components.calendar = .current
        return components.date!
    }()

    private func makeClient() async -> FakeAPIClient {
        let client = FakeAPIClient()
        await client.setBudgetOverview(Self.overview)
        await client.setCategories([Self.category])
        return client
    }

    private func makeModel(_ client: FakeAPIClient) -> BudgetsViewModel {
        BudgetsViewModel(
            client: client, period: .current(now: Self.september), now: { Self.september }
        )
    }

    @Test func loadPublishesBudgetsJoinedWithCategoriesForTheMonth() async {
        let client = await makeClient()
        let model = makeModel(client)

        await model.load()

        let content = try? #require(model.content)
        #expect(content?.overview == Self.overview)
        #expect(content?.rows.first?.name == "Test Food")
        #expect(content?.budgetedCategoryIDs == [Self.categoryID])
        let request = await client.budgetOverviewRequests.first
        #expect(request?.start == model.period.start)
        #expect(request?.end == model.period.end)
    }

    @Test func loadFailureIsSurfaced() async {
        let client = await makeClient()
        await client.setBudgetOverviewError(Boom())
        let model = makeModel(client)

        await model.load()

        #expect(model.state.tag == "failed")
    }

    @Test func cannotPageIntoAMonthThatHasNotBegun() async {
        let client = await makeClient()
        let model = makeModel(client)
        let current = model.period

        #expect(!model.canGoToNext)
        await model.goToNext()
        #expect(model.period == current)

        await model.goToPrevious()
        #expect(model.period == current.previous())
        #expect(model.canGoToNext)
        let lastRequest = await client.budgetOverviewRequests.last
        #expect(lastRequest?.start == current.previous().start)
    }

    @Test func createWritesAndRefetches() async {
        let client = await makeClient()
        let model = makeModel(client)
        await model.load()

        let saved = await model.create(categoryID: Self.categoryID, amount: 25000)

        #expect(saved)
        let created = await client.createdBudgets
        #expect(created.first?.categoryID == Self.categoryID)
        #expect(created.first?.amount == 25000)
        #expect(await client.budgetOverviewRequests.count == 2)
        #expect(model.actionFailure == nil)
    }

    @Test func aConflictIsReportedAsAlreadyBudgeted() async {
        let client = await makeClient()
        await client.setBudgetWriteError(APIError.badStatus(409))
        let model = makeModel(client)
        await model.load()

        let saved = await model.create(categoryID: Self.categoryID, amount: 25000)

        #expect(!saved)
        #expect(model.actionFailure == .alreadyBudgeted)
    }

    @Test func setAmountAndRemoveAddressTheBudget() async {
        let client = await makeClient()
        let model = makeModel(client)
        await model.load()

        #expect(await model.setAmount(Self.budget, amount: 40000))
        #expect(await model.remove(Self.budget))

        let updates = await client.budgetAmountUpdates
        #expect(updates.first?.id == Self.budget.id)
        #expect(updates.first?.amount == 40000)
        #expect(await client.deletedBudgetIDs == [Self.budget.id])
    }

    @Test func aFailedWriteKeepsTheScreenAndReportsGeneric() async {
        let client = await makeClient()
        let model = makeModel(client)
        await model.load()
        await client.setBudgetWriteError(Boom())

        let removed = await model.remove(Self.budget)

        #expect(!removed)
        #expect(model.actionFailure == .generic)
        #expect(model.content?.overview == Self.overview)
    }

    @Test func drillThroughScopesToTheCategoryAndMonth() async {
        let model = makeModel(await makeClient())

        let filter = model.drillThroughFilter(categoryID: Self.categoryID)

        #expect(filter.category == .some(Self.categoryID))
        #expect(filter.start == model.period.start)
        #expect(filter.end == model.period.end)
    }
}
