import Foundation
import Testing

@testable import TraccioCore

/// Decoding/encoding tests for the category-budget payloads (ADR 0041), plus
/// `budgetRows(_:categories:)`.
///
/// Fixtures are synthetic (`docs/engineering.md`).
struct BudgetResponseTests {
    private static let overviewJSON = #"""
        {
          "currency": "EUR",
          "budgets": [
            {
              "id": "00000000-0000-0000-0000-0000000000b1",
              "category_id": "00000000-0000-0000-0000-0000000000c2",
              "amount": 3500,
              "currency": "EUR",
              "spent": 4000,
              "remaining": -500,
              "over": true
            }
          ],
          "excluded_currencies": ["GBP"]
        }
        """#

    private static let rootID = UUID(uuidString: "00000000-0000-0000-0000-0000000000c1")!
    private static let childID = UUID(uuidString: "00000000-0000-0000-0000-0000000000c2")!

    private static func category(_ id: UUID, _ name: String, parent: UUID? = nil) -> CategoryResponse {
        CategoryResponse(
            id: id, name: name, parentID: parent, color: .orange, icon: .groceries,
            createdAt: Date(timeIntervalSince1970: 0)
        )
    }

    private static func budget(categoryID: UUID, amount: Int, spent: Int) -> BudgetResponse {
        BudgetResponse(
            id: UUID(), categoryID: categoryID, amount: amount, currency: "EUR", spent: spent,
            remaining: amount - spent, over: spent > amount
        )
    }

    @Test func decodesAnOverview() throws {
        let overview = try TraccioCore.jsonDecoder().decode(
            BudgetOverviewResponse.self, from: Data(Self.overviewJSON.utf8)
        )
        #expect(overview.currency == "EUR")
        #expect(overview.excludedCurrencies == ["GBP"])
        let budget = try #require(overview.budgets.first)
        #expect(budget.categoryID == Self.childID)
        #expect(budget.spent == 4000)
        #expect(budget.remaining == -500)
        #expect(budget.over)
    }

    @Test func rejectsAMissingSpent() {
        let json = Self.overviewJSON.replacingOccurrences(of: "\"spent\": 4000,", with: "")
        #expect(throws: DecodingError.self) {
            try TraccioCore.jsonDecoder().decode(BudgetOverviewResponse.self, from: Data(json.utf8))
        }
    }

    @Test func createRequestUsesWireNames() throws {
        let data = try JSONEncoder().encode(BudgetCreateRequest(categoryID: Self.childID, amount: 1500))
        let object = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        #expect(object["category_id"] as? String == Self.childID.uuidString)
        #expect(object["amount"] as? Int == 1500)
        #expect(object.count == 2)
    }

    @Test func rowsJoinTheCategoryAndItsParent() {
        let categories = [
            Self.category(Self.rootID, "Test Food"),
            Self.category(Self.childID, "Test Groceries", parent: Self.rootID),
        ]
        let rows = TraccioCore.budgetRows(
            [
                Self.budget(categoryID: Self.childID, amount: 1000, spent: 2500),
                Self.budget(categoryID: Self.rootID, amount: 4000, spent: 1000),
            ],
            categories: categories
        )
        #expect(rows.map(\.name) == ["Test Groceries", "Test Food"])
        #expect(rows[0].parentName == "Test Food")
        #expect(rows[1].parentName == nil)
        #expect(rows[0].fillFraction == 1)
        #expect(rows[1].fillFraction == 0.25)
        #expect(rows[0].icon == .groceries)
    }

    @Test func aRowForADeletedCategoryFallsBackToNeutral() {
        let rows = TraccioCore.budgetRows(
            [Self.budget(categoryID: UUID(), amount: 1000, spent: 0)], categories: []
        )
        #expect(rows.first?.name == nil)
        #expect(rows.first?.color == .slate)
        #expect(rows.first?.fillFraction == 0)
    }
}
