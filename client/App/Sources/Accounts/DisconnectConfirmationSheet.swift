import SwiftUI
import TraccioCore

/// "Scollegare [institution]?" — the confirmation for
/// `AccountsViewModel.confirmDisconnect(connectionID:purge:)` (ADR 0039),
/// opened from `AccountsView`'s `connectionMenu`.
///
/// A sheet, not a `.confirmationDialog`, for two independent reasons:
/// - **ADR 0039 wants the deletion preview shown before the user opts in** —
///   "the client shows what purging removes *before* the user opts in" — and
///   a two-line dialog message can't hold a per-count breakdown the way this
///   sheet's `ListSkeleton` → counts transition can.
/// - **The `Menu → confirmationDialog` handoff this feature tried twice
///   already (`b7d04c5`, `0d62ac3`) never reliably re-presented on a real
///   device** once its driving state was assigned after an `await`. Loading
///   the preview *inside* the sheet, in its own `.task`, keeps
///   `AccountsView`'s `connectionMenu` action a plain synchronous
///   `pendingDisconnect = …` — the shape that commit history already found
///   to work.
struct DisconnectConfirmationSheet: View {
    let institutionName: String
    /// Whether `AccountsViewModel.confirmDisconnect` is in flight for this
    /// connection — disables the destructive button rather than letting a
    /// second tap start a second delete.
    let isDisconnecting: Bool
    /// A failed `confirmDisconnect` attempt's message, or `nil`. Shown here
    /// rather than relying on the list's own `Banner`, which sits behind
    /// this sheet.
    var failureMessage: String?
    /// Fetches the deletion preview once presented. Returns `nil` on
    /// failure, which the sheet shows as a retryable failed state.
    let loadPreview: () async -> DeletionPreviewResponse?
    /// Called with `purge: true` when the preview has transactions
    /// (matching `AccountsViewModel.confirmDisconnect`'s own contract — see
    /// its doc comment), `false` for an empty connection.
    let onConfirm: (_ purge: Bool) -> Void
    let onCancel: () -> Void

    @State private var previewState: LoadState<DeletionPreviewResponse> = .idle

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: Spacing.cardGap) {
                    if let failureMessage {
                        Banner(message: failureMessage)
                    }
                    innerContent
                }
                .padding(Spacing.gutter)
            }
            .sheetChrome("Scollegare \(institutionName)?")
            .task { await loadPreviewNow() }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Annulla", action: onCancel)
                }
            }
        }
    }

    @ViewBuilder
    private var innerContent: some View {
        switch previewState {
        case .idle, .loading:
            ListSkeleton(count: 3)
        case .loaded(let preview):
            Card {
                Text(messageText(preview))
                    .font(Typography.body)
                    .foregroundStyle(Palette.inkSecondary)
            }
            destructiveButton(purge: preview.transactions > 0, title: buttonTitle(preview))
        case .failed:
            EmptyState(
                systemImage: "wifi.slash",
                title: "Impossibile caricare l'anteprima",
                description: "Verifica che il backend sia in esecuzione, poi riprova.",
                tone: .warning,
                actionTitle: "Riprova",
                action: { Task { await loadPreviewNow() } }
            )
        }
    }

    private func destructiveButton(purge: Bool, title: String) -> some View {
        Button(role: .destructive) {
            onConfirm(purge)
        } label: {
            Text(title)
                .font(Typography.body.weight(.semibold))
                .frame(maxWidth: .infinity)
                .padding(.vertical, 14)
        }
        .buttonStyle(.plain)
        .foregroundStyle(Palette.warning)
        .disabled(isDisconnecting)
    }

    /// A connection with no movement (the common case — a bank picked by
    /// mistake, or one that turned out to expose nothing over PSD2) reads as
    /// a plain confirmation; one with real history spells out exactly what
    /// goes with it, since `purge: true` is irreversible (ADR 0039).
    private func messageText(_ preview: DeletionPreviewResponse) -> String {
        guard preview.transactions > 0 else {
            return "Il conto verrà rimosso da Traccio."
        }
        let accountWord = preview.accounts == 1 ? "conto" : "conti"
        let transactionWord = preview.transactions == 1 ? "movimento" : "movimenti"
        var message =
            "Verranno eliminati \(preview.accounts) \(accountWord) e \(preview.transactions) \(transactionWord)"
        if preview.transfers > 0 || preview.advances > 0 {
            message += ", inclusi i trasferimenti e gli anticipi collegati"
        }
        message += ". L'operazione non è reversibile."
        return message
    }

    private func buttonTitle(_ preview: DeletionPreviewResponse) -> String {
        preview.transactions > 0 ? "Scollega ed elimina tutto" : "Scollega"
    }

    private func loadPreviewNow() async {
        previewState = .loading
        if let preview = await loadPreview() {
            previewState = .loaded(preview)
        } else {
            previewState = .failed
        }
    }
}
