/// What deleting a connection would remove, from `GET
/// /connections/{id}/deletion-preview` (ADR 0039).
///
/// Mirrors the `DeletionPreviewResponse` schema in `docs/api/openapi.json`.
/// Feeds the confirmation dialog shown before the user opts into
/// `deleteConnection(id:purge: true)` on a connection that holds real data.
public struct DeletionPreviewResponse: Codable, Sendable, Equatable {
    /// How many accounts the connection owns.
    public let accounts: Int
    /// How many transactions those accounts hold, combined.
    public let transactions: Int
    /// How many confirmed transfers have a leg among them.
    public let transfers: Int
    /// How many advances are on one of them.
    public let advances: Int

    public init(accounts: Int, transactions: Int, transfers: Int, advances: Int) {
        self.accounts = accounts
        self.transactions = transactions
        self.transfers = transfers
        self.advances = advances
    }
}
