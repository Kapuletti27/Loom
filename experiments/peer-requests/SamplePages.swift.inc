    private typealias Sample = ModerationSampleServer
    private var stage = 0
    private var waitingFor = -1
    private func pendingCheck(_ line: Int = #line) {
        guard waitingFor != line else { return }
        waitingFor = line
        Sample.trace("wait-\(stage)-\(line)")
    }
    private var startedAt = 0
    private var flags = [String: Bool]()

    private func seedModerationSample(_ context: StartContext, id: String) {
        Sample.trace(context.account.peerId == Sample.owner ? "owner" : "wrong-account")
        guard context.account.peerId == Sample.owner, TelegramStart.press == nil,
              ProcessInfo.processInfo.environment["TG_SAMPLE_REVISION_3885"] == Sample.version else {
            return start.warn("page-refused \(id)")
        }
        isLoading = true
        let peerId = Sample.channel
        let channel = TelegramChannel(id: peerId, accessHash: .personal(7_770_350), title: "Rights sample",
            username: nil, photo: [], creationDate: 1_700_000_000, version: 0, participationStatus: .member,
            info: .group(.init(flags: [])), flags: [.isCreator], restrictionInfo: nil, adminRights: nil,
            bannedRights: nil, defaultBannedRights: TelegramChatBannedRights(flags: [], untilDate: .max),
            usernames: [], storiesHidden: nil, nameColor: nil, backgroundEmojiId: nil, profileColor: nil,
            profileBackgroundEmojiId: nil, emojiStatus: nil, approximateBoostLevel: nil, subscriptionUntilDate: nil,
            verificationIconFileId: nil, sendPaidMessageStars: nil, linkedMonoforumId: nil)
        _ = (context.account.postbox.transaction { transaction -> Bool in
            transaction.updatePeersInternal([channel], update: { _, updated in updated })
            transaction.updatePeerCachedData(peerIds: [peerId]) { _, _ in
                CachedChannelData().withUpdatedParticipantsSummary(
                    .init(memberCount: 2, adminCount: 1, bannedCount: 0, kickedCount: 0))
            }
            return transaction.getPeer(peerId) is TelegramChannel
        } |> deliverOnMainQueue).start(next: { [weak self] seeded in
            guard let self else { return }
            self.isLoading = false
            guard seeded else { return self.start.warn("page-refused \(id)") }
            Sample.trace("seeded")
            self.stage = 0
            self.startedAt = 0
            self.flags = ["seeded": true]
            self.open(id, ["peerId": .string(String(peerId.toInt64()))], nil, ["peerId": peerId])
        })
    }

    private func exerciseModerationSample(_ page: Shown) {
        let member = Value.string(String(Sample.member.toInt64()))
        let peer = Value.string(String(Sample.channel.toInt64()))
        func field(_ name: String, _ record: Value?) -> Value? {
            guard case let .record(fields)? = record else { return nil }
            return fields[name]
        }
        func advance(_ flag: String) {
            Sample.trace(flag)
            flags[flag] = true
            stage += 1
            startedAt = page.steps
        }
        func finish(_ flag: String) {
            Sample.trace(flag)
            flags[flag] = true
            reportAndClose(page, flags)
        }
        if page.steps - startedAt > 240 { return finish("timeout") }
        guard page.steps - startedAt >= 8 else { return }
        let host = (page.screen as? LoomScreenModal)?.screen ?? page.screen as? LoomScreenController
        guard let host, host.screenId == page.id, let view = host.loomView,
              view.window === start.window, view.runtime.value(of: "peerId") == peer else { return pendingCheck() }
        guard view.runtime.lastActionError == nil else { return finish("actionError") }
        let data = view.runtime.value(of: "data")
        guard field("ready", data) == .bool(true), field("isCreator", data) == .bool(true),
              field("memberCount", data) == .int(2) else { return pendingCheck() }
        if page.id == "peer.permissions" {
            guard field("kind", data) == .string("channel"), field("defaultFlags", data) == .int(0),
                  view.runtime.value(of: "seeded") == .bool(true),
                  Sample.shared.answered("banned"),
                  let media = view.element(id: "perm.4") else { return pendingCheck() }
            if stage == 0 {
                guard view.runtime.value(of: "mediaRevealed") == .bool(false), view.element(id: "perm.16") == nil,
                      let action = media.style.onTap else { return pendingCheck() }
                advance("permissionsLoaded")
                view.runtime.perform(action: action, on: media)
            } else if view.runtime.value(of: "mediaRevealed") == .bool(true), view.element(id: "perm.16") != nil,
                      view.runtime.value(of: "modifiedFlags") == .null {
                finish("mediaExpanded")
            } else { pendingCheck() }
            return
        }
        guard page.id == "peer.members", field("isChannel", data) == .bool(false),
              field("canManageRanks", data) == .bool(true), Sample.shared.answered("contacts"), Sample.shared.answered("recent"),
              let rows = field("recent", data)?.asList, rows.count == 1,
              field("id", rows.first) == member, field("title", rows.first) == .string("Robin"),
              field("role", rows.first) == .string("member"), field("rank", rows.first) == .string("Lab") else { return pendingCheck() }
        switch stage {
        case 0:
            guard view.runtime.value(of: "editing") == .bool(false),
                  view.inspectionRows().contains(where: { $0["visible"] as? Bool == true && $0["text"] as? String == "Robin" }) else { return pendingCheck() }
            guard host.handle("barButton", ["edit"]) else { return finish("editError") }
            advance("memberVisible")
        case 1:
            guard view.runtime.value(of: "editing") == .bool(true) else { return pendingCheck() }
            guard host.handle("barButton", ["edit"]) else { return finish("editError") }
            advance("editEnabled")
        case 2:
            guard view.runtime.value(of: "editing") == .bool(false) else { return pendingCheck() }
            guard host.handle("picked", [.record(["peer": member, "action": "editTag"])]) else { return finish("pickError") }
            advance("editTagRequested")
        default:
            let cards = LoomModals.controllers(in: start.window).compactMap { ($0 as? LoomScreenModal)?.screen }
            let sheets = cards.filter { $0.screenId == "channel.participant" }
            guard sheets.count == 1, let sheet = sheets.first, let form = sheet.loomView,
                  form.window === start.window, form.runtime.lastActionError == nil,
                  form.runtime.value(of: "peerId") == peer, form.runtime.value(of: "memberId") == member,
                  form.runtime.value(of: "memberName") == .string("Robin"), form.runtime.value(of: "isSelf") == .bool(false),
                  form.runtime.value(of: "initialTag") == .string("Lab"), form.runtime.value(of: "saving") == .bool(stage == 5),
                  field("enabled", form.runtime.value(of: "button")) == .bool(true),
                  form.element(id: "tag_input") != nil, let preview = form.element(id: "tag_preview"),
                  preview.frame.width > 0, preview.frame.height > 0 else { return pendingCheck() }
            if stage == 3 {
                guard form.runtime.value(of: "tagInput") == .string("Lab"), preview.style.image == "member-tag:Lab" else { return pendingCheck() }
                guard sheet.handle("input", ["tag_input", "Helper"]) else { return finish("inputError") }
                advance("participantLoaded")
            } else if form.runtime.value(of: "tagInput") == .string("Helper"), preview.style.image == "member-tag:Helper" {
                switch stage {
                case 4:
                    guard sheet.handle("primary") else { return finish("submitError") }
                    advance("previewUpdated")
                case 5:
                    guard field("loading", form.runtime.value(of: "button")) == .bool(true),
                          Sample.shared.answered("member"), Sample.shared.refuseRankChange() else { return pendingCheck() }
                    advance("rankRequestMatched")
                case 6:
                    guard field("loading", form.runtime.value(of: "button")) == .bool(false) else { return pendingCheck() }
                    finish("refusalKeptFormOpen")
                default: finish("unexpectedStage")
                }
            } else { pendingCheck() }
        }
    }
