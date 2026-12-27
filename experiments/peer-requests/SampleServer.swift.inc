// Built only in the disposable Debug checkout. There is no upstream engine.
final class ModerationSampleServer: OfflineServer {
    static let shared = ModerationSampleServer()
    static let channel = PeerId(namespace: Namespaces.Peer.CloudChannel, id: ._internalFromInt64Value(7_770_350))
    static let member = PeerId(namespace: Namespaces.Peer.CloudUser, id: ._internalFromInt64Value(7_770_351))
    static let owner = PeerId(namespace: Namespaces.Peer.CloudUser, id: ._internalFromInt64Value(7_770_001))
    static let version = "__REVISION__"
    private let answers = Atomic<Set<String>>(value: [])
    private let attempts = Atomic(value: 0)
    private let pending = Atomic<NetworkEngineRequest?>(value: nil)

    func answered(_ kind: String) -> Bool { answers.with { $0.contains(kind) } }

    func refuseRankChange() -> Bool {
        guard let request = pending.swap(nil) else { return false }
        request.completed(.failure(.init(error: MTRpcError(errorCode: 400, errorDescription: "RANK_CHANGE_FORBIDDEN"),
                                         info: .init(timestamp: 0, networkType: 0, duration: 0))))
        return true
    }

    override func add(_ request: NetworkEngineRequest) -> Disposable {
        let name = request.shortMetadata.description
        if name.contains("messages.editChatParticipantRank"), request.payload == Data([__EDIT_RANK__]),
           attempts.modify({ $0 + 1 }) == 1 {
            _ = pending.swap(request)
            return ActionDisposable { [pending] in _ = pending.modify { $0 === request ? nil : $0 } }
        }
        if ["channels.edit", "channels.toggle", "channels.invite", "messages.editChat", "messages.toggle", "messages.send"].contains(where: { name.contains($0) }) {
            FileHandle.standardError.write(Data("sample-mutation-refused\n".utf8))
            return EmptyDisposable
        }
        let kind: String, reply: Data
        if name.contains("channels.getParticipant"), request.payload == Data([__LOOKUP_MEMBER__]) {
            kind = "member"
            reply = Data([__SINGLE_MEMBER__])
        } else {
            guard name.contains("channels.getParticipants"),
                  request.payload.starts(with: [__INPUT_CHANNEL__]) else { return EmptyDisposable }
            switch Array(request.payload.dropFirst(24).prefix(4)) {
            case [__RECENT__]: kind = "recent"
            case [__CONTACTS__]: kind = "contacts"
            case [__BANNED__]: kind = "banned"
            default: return EmptyDisposable
            }
            reply = kind == "recent" ? Data([__MEMBER_PAGE__]) : Data([__EMPTY_PAGE__])
        }
        // Follow PageWiringTests through TelegramCore's own response parser.
        guard let result = request.parse(reply) else {
            FileHandle.standardError.write(Data("sample-invalid-page\n".utf8))
            return EmptyDisposable
        }
        let cancelled = Atomic(value: false)
        Queue.mainQueue().async { [self] in
            guard !cancelled.with({ $0 }) else { return }
            _ = answers.modify { $0.union([kind]) }
            request.completed(.success(.init(result: result, info: .init(timestamp: 0, networkType: 0, duration: 0))))
        }
        return ActionDisposable { _ = cancelled.modify { _ in true } }
    }
}
