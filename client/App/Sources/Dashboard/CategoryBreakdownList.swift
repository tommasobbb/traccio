import SwiftUI
import TraccioCore

/// The full-width, interactive replacement for the dashboard's old
/// position-paired legend (2026-08-26 revision, ADR 0008) — one
/// `BreakdownRowView` per `TraccioCore.CategoryBreakdownRow`, and this list's
/// own accessible representation of the (`.accessibilityHidden(true)`) donut.
///
/// A direct-spending remainder row (`row.isDirectRemainder`) never gets
/// `onDrillThrough`: `GET /transactions?category_id=<root>` rolls a root's
/// children into the result (ADR 0018), so it cannot express "this root's
/// own transactions, excluding its children" — the one filter this
/// particular row would need. Rather than drill through to a result that
/// silently includes more than the row shows, it stays a plain, non-tappable
/// row (see `DashboardViewModel.drillThroughFilter(categoryID:)`'s own doc
/// comment).
///
/// `onDrillThrough` itself is `nil`-able for the same reason, at the whole
/// list's level: `MealVoucherCard` (ADR 0029) has no per-account filter on
/// `GET /transactions` to drill through to, so every one of its rows must
/// stay non-tappable, not just the remainder ones. Passing a real closure
/// there would make `BreakdownRowView` wrap the row in a `Button` and add
/// `.isButton` — a tappable affordance whose tap does nothing, which is
/// worse than no affordance at all.
struct CategoryBreakdownList: View {
    let rows: [CategoryBreakdownRow]
    let currency: String
    let totalSpending: Int
    let expandedRootIDs: Set<UUID>
    /// The donut's current selection, lighting up the matching root row —
    /// `.none` (the default) for a list with no donut beside it, e.g.
    /// `MealVoucherCard`.
    var highlighted: DashboardViewModel.DonutSelection = .none
    let onToggleExpanded: (UUID) -> Void
    var onDrillThrough: ((UUID?) -> Void)?

    var body: some View {
        VStack(spacing: 0) {
            ForEach(rows) { row in
                BreakdownRowView(
                    row: row,
                    currency: currency,
                    totalSpending: totalSpending,
                    isExpanded: row.categoryID.map(expandedRootIDs.contains) ?? false,
                    onToggleExpanded: {
                        if let categoryID = row.categoryID {
                            onToggleExpanded(categoryID)
                        }
                    },
                    onDrillThrough: row.isDirectRemainder
                        ? nil : onDrillThrough.map { drill in { drill(row.categoryID) } }
                )
                .padding(.vertical, 8)
                .background {
                    RoundedRectangle(cornerRadius: Radius.tile, style: .continuous)
                        .fill(Palette.neutralFill)
                        .padding(.horizontal, -8)
                        .opacity(isHighlighted(row) ? 1 : 0)
                }
                if row.id != rows.last?.id {
                    Divider().overlay(Palette.separatorSubtle)
                }
            }
        }
        .animation(.spring(response: 0.3, dampingFraction: 0.8), value: highlighted)
    }

    /// Donut segments are root-level only, so only a root row (not a child,
    /// not a root's direct-spending remainder) can match the selection;
    /// `nil` matches the "Senza categoria" row.
    private func isHighlighted(_ row: CategoryBreakdownRow) -> Bool {
        row.depth == 0 && !row.isDirectRemainder && highlighted == .category(row.categoryID)
    }
}
