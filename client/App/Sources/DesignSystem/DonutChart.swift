import SwiftUI
import TraccioCore

/// The dashboard's "Per categoria" donut ring — pure presentation, drawn from
/// the geometry `TraccioCore.donutSegments(_:)` already computed and tested,
/// tap-to-select backed by the pure `TraccioCore.fraction(forPoint:in:)`/
/// `segment(atFraction:in:)` hit test (2026-08-26 revision, ADR 0008).
///
/// Uses the `Circle().trim(from:to:)` idiom rather than Swift Charts'
/// `SectorMark`, per ADR 0008's hand-styled direction: the mockup's rounded
/// caps and inset track (`docs/design/canvas/Main.dc.html`) are
/// straightforward here and awkward to coax out of a chart library, and the
/// arithmetic that actually needs verifying already lives — and is tested —
/// in `TraccioCore`, not in this view.
///
/// Decorative only, `.accessibilityHidden(true)`: `CategoryBreakdownList`
/// rendered alongside it in `DashboardView` is the accessible
/// representation, one focusable, activatable row per category with its
/// name, amount, and percentage as text.
struct DonutChart: View {
    let segments: [DonutSegment]
    /// The currently highlighted category, or `.none`. Read-only here — a
    /// tap resolves a segment and reports it via `onSelect`, letting
    /// `DashboardViewModel` own the toggle-on-same-tap logic in one place
    /// rather than duplicating it between this view and
    /// `CategoryBreakdownList`.
    let selection: DashboardViewModel.DonutSelection
    /// A tap on a segment — the view model toggles it.
    let onSelect: (UUID?) -> Void
    /// A drag crossing onto a segment — the view model sets it without
    /// toggling, so dragging back onto the selected segment keeps it.
    let onScrub: (UUID?) -> Void
    /// A tap in the ring's hole — back to no selection.
    let onClear: () -> Void
    var diameter: CGFloat = 96
    var lineWidth: CGFloat = 14
    /// Drives the draw-in on appear — each segment starts collapsed to its
    /// own `startFraction` and animates out to `endFraction`, rather than
    /// popping in already drawn.
    @State private var isDrawn = false

    var body: some View {
        ZStack {
            Circle()
                .stroke(Palette.neutralFill, style: StrokeStyle(lineWidth: lineWidth))
            ForEach(Array(segments.enumerated()), id: \.offset) { _, segment in
                Circle()
                    .trim(
                        from: segment.startFraction,
                        to: isDrawn ? segment.endFraction : segment.startFraction
                    )
                    .stroke(
                        Palette.color(segment.color),
                        style: StrokeStyle(lineWidth: strokeWidth(for: segment), lineCap: .round)
                    )
                    .opacity(opacity(for: segment))
                    // Circle().trim starts at 3 o'clock; rotate so fraction 0
                    // lands at 12 o'clock, matching the mockup and
                    // TraccioCore.fraction(forPoint:in:)'s own convention.
                    .rotationEffect(.degrees(-90))
            }
        }
        .animation(.spring(response: 0.3, dampingFraction: 0.8), value: selection)
        .frame(width: diameter, height: diameter)
        .contentShape(Circle())
        .gesture(scrubGesture)
        .accessibilityHidden(true)
        .sensoryFeedback(.selection, trigger: selection)
        .onAppear {
            withAnimation(.easeOut(duration: 0.6)) {
                isDrawn = true
            }
        }
    }

    // MARK: Gesture

    /// Same shape as `BucketBarsChart`'s scrub: dragging selects whichever
    /// segment is under the finger (reported only when it changes, so the
    /// selection haptic ticks once per segment crossed, and a finger in the
    /// hole or off the ring keeps the last one); a drag that barely moved is
    /// a tap — toggle the segment, or clear the selection from the hole.
    private var scrubGesture: some Gesture {
        DragGesture(minimumDistance: 0)
            .onChanged { value in
                let movedFar = abs(value.translation.width) > 5 || abs(value.translation.height) > 5
                guard movedFar, let hit = hit(at: value.location),
                    selection != .category(hit.categoryID)
                else { return }
                onScrub(hit.categoryID)
            }
            .onEnded { value in
                let movedFar = abs(value.translation.width) > 5 || abs(value.translation.height) > 5
                guard !movedFar else { return }
                if let hit = hit(at: value.location) {
                    onSelect(hit.categoryID)
                } else if isInHole(value.location) {
                    onClear()
                }
            }
    }

    private func hit(at location: CGPoint) -> DonutSegment? {
        let geometry = DonutGeometry(diameter: Double(diameter), lineWidth: Double(lineWidth))
        guard let fraction = TraccioCore.fraction(forPoint: centered(location), in: geometry) else { return nil }
        return TraccioCore.segment(atFraction: fraction, in: segments)
    }

    private func isInHole(_ location: CGPoint) -> Bool {
        let point = centered(location)
        let innerRadius = Double(diameter / 2 - lineWidth)
        return (point.x * point.x + point.y * point.y).squareRoot() < innerRadius
    }

    private func centered(_ location: CGPoint) -> (x: Double, y: Double) {
        let center = diameter / 2
        return (x: Double(location.x - center), y: Double(location.y - center))
    }

    private func isSelected(_ segment: DonutSegment) -> Bool {
        selection == .category(segment.categoryID)
    }

    /// Full opacity when nothing is selected (the original, non-interactive
    /// look) or for the selected segment itself; every other segment dims to
    /// let the selection read clearly.
    private func opacity(for segment: DonutSegment) -> Double {
        guard selection != .none else { return 1 }
        return isSelected(segment) ? 1 : 0.35
    }

    private func strokeWidth(for segment: DonutSegment) -> CGFloat {
        isSelected(segment) ? lineWidth * 1.3 : lineWidth
    }
}

#Preview {
    DonutChart(
        segments: TraccioCore.donutSegments([
            CategoryGroupSummaryResponse(
                categoryID: UUID(), categoryName: "Casa", color: .indigo, icon: nil, spending: 42000,
                income: 0, transactionCount: 4, directSpending: 42000, directIncome: 0,
                directTransactionCount: 4
            ),
            CategoryGroupSummaryResponse(
                categoryID: UUID(), categoryName: "Alimentari", color: .green, icon: nil,
                spending: 31100, income: 0, transactionCount: 12, directSpending: 31100,
                directIncome: 0, directTransactionCount: 12
            ),
            CategoryGroupSummaryResponse(
                categoryID: nil, categoryName: nil, color: .slate, icon: nil, spending: 26000,
                income: 0, transactionCount: 5, directSpending: 26000, directIncome: 0,
                directTransactionCount: 5
            ),
        ]),
        selection: .none,
        onSelect: { _ in },
        onScrub: { _ in },
        onClear: {}
    )
    .padding(40)
    .background(Palette.background)
}
