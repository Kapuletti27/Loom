    private let musicVersion = "__REVISION__"
    private let musicPeer = PeerId(namespace: Namespaces.Peer.CloudUser, id: ._internalFromInt64Value(7_774_321))
    private var player: APChatMusicController?
    private var phase = 0, lastStep = 0, firstVisible = Int.max, pageCount = 0
    private var lastTime: Double?
    private var played: [Int] = []
    private var launch: MessageId?
    private let seen = Atomic<Set<MessageId>>(value: [])
    private var initial = Set<MessageId>()
    private func musicTrace(_ value: String) { FileHandle.standardError.write(Data(("queue-test " + value + "\n").utf8)) }

    private func seedMusic(_ context: StartContext) {
        let env = ProcessInfo.processInfo.environment
        guard env["TG_SAMPLE_REVISION_3882"] == musicVersion, TelegramStart.press == nil,
              context.account.peerId == PeerId(namespace: Namespaces.Peer.CloudUser, id: ._internalFromInt64Value(7_770_001)),
              let path = env["TG_MUSIC_FIXTURES"], let bytes = FileManager.default.contents(atPath: path + "/silence.m4a"),
              let image = FileManager.default.contents(atPath: path + "/cover.jpg") else { return start.warn("page-refused sample") }
        musicTrace("seeding")
        isLoading = true
        let peer = musicPeer, account = context.account, cover = LocalFileMediaResource(fileId: 600_000)
        let user = TelegramUser(id: peer, accessHash: .personal(peer.toInt64()), firstName: "Queue", lastName: "Sample", username: nil,
            phone: nil, photo: [], botInfo: nil, restrictionInfo: nil, flags: [], emojiStatus: nil, usernames: [], storiesHidden: nil,
            nameColor: nil, backgroundEmojiId: nil, profileColor: nil, profileBackgroundEmojiId: nil, subscriberCount: nil, verificationIconFileId: nil)
        account.postbox.mediaBox.storeResourceData(cover.id, data: image, synchronous: true)
        let preview = TelegramMediaImageRepresentation(dimensions: PixelDimensions(width: 40, height: 40), resource: cover, progressiveSizes: [], immediateThumbnailData: nil, hasVideo: false, isPersonal: false)
        let now = Int32(Date().timeIntervalSince1970)
        var messages = [StoreMessage]()
        for index in Int32(1)...321 {
            let resource = LocalFileMediaResource(fileId: 600_000 + Int64(index))
            account.postbox.mediaBox.storeResourceData(resource.id, data: bytes, synchronous: true)
            let file = TelegramMediaFile(fileId: MediaId(namespace: Namespaces.Media.LocalFile, id: 600_000 + Int64(index)), partialReference: nil,
                resource: resource, previewRepresentations: [preview], videoThumbnails: [], immediateThumbnailData: nil,
                mimeType: "audio/mp4", size: Int64(bytes.count),
                attributes: [.Audio(isVoice: false, duration: 90, title: "Queue test \(index)", performer: "Offline", waveform: nil),
                             .FileName(fileName: "Track \(index).m4a")], alternativeRepresentations: [])
            let id = MessageId(peerId: peer, namespace: Namespaces.Message.Cloud, id: index)
            messages.append(StoreMessage(id: id, customStableId: nil, globallyUniqueId: nil, groupingKey: nil, threadId: nil,
                timestamp: now - 400 + index, flags: [.Incoming], tags: [.music], globalTags: [], localTags: [],
                forwardInfo: nil, authorId: peer, text: "", attributes: [], media: [file]))
        }
        _ = (account.postbox.transaction { transaction -> Bool in
            transaction.updatePeersInternal([user], update: { _, updated in updated })
            _ = transaction.addMessages(messages, location: .UpperHistoryBlock)
            for tag in [nil, .music] as [MessageTags?] {
                transaction.closeHistoryRange(peerId: peer, threadId: nil, namespace: Namespaces.Message.Cloud, space: tag.map { .tag($0) } ?? .everywhere, range: 1 ... Int32.max)
            }
            return true
        } |> deliverOnMainQueue).start(next: { [weak self] _ in
            guard let self else { return }
            self.launch = MessageId(peerId: peer, namespace: Namespaces.Message.Cloud, id: 321)
            self.isLoading = false
        })
    }

    private func startMusic(_ context: StartContext, _ id: MessageId) {
        launch = nil
        isLoading = true
        _ = (context.account.postbox.transaction { $0.getMessage(id) } |> deliverOnMainQueue).start(next: { [weak self] message in
            guard let self, let message else { return }
            let p = APChatMusicController(context: context, chatLocationInput: .peer(peerId: id.peerId, threadId: nil),
                                          isScheduled: false, index: MessageIndex(message), volume: 0, messages: [])
            self.player = p
            let seen = self.seen
            p.messageFilter = { message in
                _ = seen.modify { current in var copy = current; copy.insert(message.id); return copy }
                return true
            }
            self.musicTrace("starting")
            p.show()
            p.start()
            self.isLoading = false
        })
    }

    private func musicId(_ number: Int) -> MessageId {
        MessageId(peerId: musicPeer, namespace: Namespaces.Message.Cloud, id: Int32(number))
    }

    private func progress(_ target: Int, _ player: APChatMusicController) -> Double? {
        guard case let .song(message)? = player.currentSong?.entry, message.id == musicId(target),
              player.currentSong?.resource.id == LocalFileMediaResource(fileId: 600_000 + Int64(target)).id,
              player.state.status == .playing, case let .playing(time, duration, _)? = player.currentSong?.state,
              duration > 0, time.isFinite, time > 0 else { return nil }
        return time
    }

    private func exerciseMusic(_ page: Shown) {
        func field(_ name: String, _ record: Value?) -> Value? {
            guard case let .record(fields)? = record else { return nil }
            return fields[name]
        }
        func next(_ stage: Int) {
            phase = stage
            lastStep = page.steps
            lastTime = nil
            musicTrace("stage-\(stage)")
        }
        func finish(_ result: String) {
            let fields: [String: Any] = ["result": result, "pages": pageCount, "started": initial.count,
                                         "outside": !initial.contains(musicId(41)), "played": played, "stage": phase]
            guard result == "selected-and-advanced" || result == "still-playing-nearby",
                  let current = self.player, let number = played.last, current.pause() else {
                return reportAndClose(page, fields)
            }
            timer?.invalidate()
            func stillPaused() -> Bool {
                guard APController.current(current.context) === current, current.state.status == .paused,
                      case let .song(message)? = current.currentSong?.entry, message.id == self.musicId(number) else { return false }
                return true
            }
            func cpuTime() -> Double {
                var time = timespec()
                guard clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &time) == 0 else { return -1 }
                return Double(time.tv_sec) + Double(time.tv_nsec) * 1e-9
            }
            musicTrace("paused")
            DispatchQueue.main.asyncAfter(deadline: .now() + 12) { [self] in
                let wall = ProcessInfo.processInfo.systemUptime, cpu = cpuTime()
                guard stillPaused(), cpu >= 0 else { return start.warn("page-refused unstable-pause") }
                musicTrace("idle-start")
                DispatchQueue.main.asyncAfter(deadline: .now() + 60) { [self] in
                    let used = cpuTime() - cpu, elapsed = ProcessInfo.processInfo.systemUptime - wall
                    guard stillPaused(), used >= 0 else { return start.warn("page-refused unstable-end") }
                    musicTrace("idle-end")
                    var report = fields
                    report["idleSeconds"] = elapsed
                    report["cpuSeconds"] = used
                    reportAndClose(page, report)
                    advance()
                }
            }
        }
        let ticks = page.steps - lastStep
        guard ticks < 300 else { return finish("timeout") }
        guard ticks > 6 else { return }
        let host = (page.screen as? LoomScreenModal)?.screen ?? page.screen as? LoomScreenController
        guard let host, let view = host.loomView, let player, APController.current(player.context) === player else { return }
        guard view.runtime.lastActionError == nil else { return finish("actionError") }
        let data = view.runtime.value(of: "tracks")
        guard field("mode", data) == .string("chat"), let rows = field("items", data)?.asList, !rows.isEmpty else { return }
        func key(_ number: Int) -> String? {
            guard let row = rows.first(where: { field("message", $0) == .int(number) }) else { return nil }
            return field("id", row)?.asString
        }
        func press(_ number: Int) -> Bool {
            guard let key = key(number) else { return false }
            view.updateNow()
            if let target = controls(page.screen, menu: false).first(where: { !$0.secondary && $0.name == key }),
               let stage = RenderWindows.current.stage, stage.window === start.window {
                musicTrace("pressed-\(number)")
                let point = target.point
                for kind: UInt32 in 0...2 {
                    if stage.takesMouse(kind, point, button: 0) { continue }
                    let local = stage.drawn(point, held: kind == 2)
                    stage.handling(kind, point, button: 0, clicks: 1, modifiers: 0) {
                        switch kind {
                        case 0: stage.screen.move(local, held: false, modifiers: 0)
                        case 1: stage.screen.down(local, button: 0, clicks: 1, modifiers: 0)
                        default: stage.screen.up(local, button: 0, clicks: 1, modifiers: 0)
                        }
                    }
                }
                return true
            }
            if ticks % 10 == 0, !view.reveal(id: key, flash: false), let scroll = view.firstScroll(),
               let row = rows.firstIndex(where: { field("id", $0) == .string(key) }) {
                let compact = view.runtime.value(of: "compact") == .bool(true)
                let y = compact ? 49 * row : 377 + 56 * row
                view.scroll(scroll, toOffset: CGFloat(max(0, y - 100)), animated: false)
            }
            return false
        }
        func advancing(_ number: Int) -> Bool {
            let playback = view.runtime.value(of: "playback")
            guard let time = progress(number, player), let key = key(number),
                  field("trackId", playback) == .string(key), field("playing", playback) == .bool(true) else { return false }
            if let previous = lastTime { return time > previous }
            lastTime = time
            return false
        }
        switch phase {
        case 0:
            guard advancing(321), press(320) else { return }
            played.append(321)
            next(1)
        case 1:
            guard advancing(320) else { return }
            played.append(320)
            next(2)
        case 2:
            if key(41) != nil {
                guard pageCount >= 2, progress(320, player) != nil, press(41) else { return }
                next(3)
            } else if let oldest = rows.compactMap({ field("message", $0)?.asInt }).min(), oldest < firstVisible, field("hasEarlier", data) == .bool(true) {
                firstVisible = oldest
                pageCount += 1
                guard host.handle("playlistScrolled", [.double(1000), .double(0)]) else { return finish("pageError") }
                next(2)
            }
        case 3:
            if advancing(41) {
                played.append(41)
                guard host.handle("control", ["next"]) else { return finish("nextError") }
                next(4)
            } else if ticks > 120, progress(320, player) != nil, field("trackId", view.runtime.value(of: "playback")) == .string(LoomMediaImages.key(musicId(320))) {
                finish("still-playing-nearby")
            }
        default:
            guard advancing(42) else { return }
            played.append(42)
            finish("selected-and-advanced")
        }
    }
