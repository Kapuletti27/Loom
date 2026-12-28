    #if os(Linux) && DEBUG
    // Only a disposable synthetic chat. A merge changes the one live UI model, never Postbox.
    private var key3435: AnyHashable?
    private var element3435: ObjectIdentifier?
    private var phase3435 = 0

    private static func trace3435(_ name: String) {
        FileHandle.standardError.write(Data(("row-3435-phase " + name + "\n").utf8))
    }

    private func install3435() {
        let env = ProcessInfo.processInfo.environment
        guard let mode = env["ROW3435"], let home = env["HOME"] else { return }
        let args = ["--root", home + "/profile", "--sample", home + "/empty", "--open", "chat.screen",
                    "--peer", "7770002", "--day", "--size", "1160x760"]
        guard ["clip", "control"].contains(mode), Array(CommandLine.arguments.dropFirst()) == args,
              env["TG_OFFLINE_SEED_ONLINE"] == nil else { stop3435("arguments") }
        Self.trace3435("armed")
        poll3435(clip: mode == "clip", previous: nil, stable: 0, remaining: 240)
    }

    private func stop3435(_ stage: String) -> Never {
        FileHandle.standardError.write(Data(("row-3435-error " + stage + "\n").utf8))
        exit(74)
    }

    private func poll3435(clip: Bool, previous: ObjectIdentifier?, stable: Int, remaining: Int) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) { [weak self] in
            guard let self else { return Self.trace3435("detached") }
            if remaining == 240 { Self.trace3435("poll") }
            guard remaining > 0 else { self.stop3435("no-visible-seed") }
            let matches = self.model.visibleItems().map { $0.0 }.filter {
                guard let item = $0 as? ChatHistoryMessageRow, let m = item.message else { return false }
                return !item.isIncoming && m.id.peerId.toInt64() == 7_770_002 &&
                    m.text == "the album is on example.org/trip with code 4815"
            }
            guard matches.count <= 1 else { self.stop3435("ambiguous-seed") }
            guard self.list.view.window != nil, !self.hasActiveScrollGlide,
                  let item = matches.first, let key = self.list.drawnKey(for: item),
                  let row = self.list.realizedRowElement(key: key), row.frame.height >= 12,
                  self.model.visibleHeight(of: item) >= item.height - 0.5 else {
                return self.poll3435(clip: clip, previous: nil, stable: 0, remaining: remaining - 1)
            }
            let token = ObjectIdentifier(row)
            if previous != token || stable < 4 {
                return self.poll3435(clip: clip, previous: token, stable: previous == token ? stable + 1 : 0, remaining: remaining - 1)
            }
            Self.trace3435("candidate")
            self.prepare3435(item, row, key, clip)
        }
    }

    private func prepare3435(_ item: HostedRowItem, _ row: Element, _ key: Int, _ clip: Bool) {
        guard let surface = list.view.surface as? LoomRenderer.Screen,
              item.animatable, !model.instantRowGeometry, !motion.isActive,
              !surface.shownFrame(of: row).isClipped else { stop3435("surface") }
        Self.trace3435("stable")
        let full = row.frame.height, id = item.stableId
        if clip { surface.moveRow(row, by: nil, fades: false, from: full * 0.1, duration: 2, curve: "linear") }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { [weak self] in
            guard let self else { return Self.trace3435("detached") }
            guard self.list.view.window != nil, self.list.view.surface === surface,
                  self.model.item(stableId: id) === item, let i = self.model.index(of: item),
                  self.model.item(at: i) === item, self.list.drawnKey(for: item) == key,
                  self.list.realizedRowElement(key: key) === row, abs(row.frame.height - full) < 0.1,
                  self.model.visibleHeight(of: item) >= item.height - 0.5, !self.motion.isActive
                else { self.stop3435("changed-row") }
            let shown = surface.shownFrame(of: row)
            let ratio = shown.frame.height / full
            guard shown.isClipped == clip, clip ? (ratio > 0.20 && ratio < 0.49) : abs(ratio - 1) < 0.01
                else { self.stop3435("pose") }
            let count = self.model.count
            self.key3435 = id
            self.element3435 = ObjectIdentifier(row)
            surface.watch3435(id)
            Self.trace3435("merging")
            let change = ChatHistoryTransition(deleted: [i], inserted: [], updated: [], animated: true,
                                               state: .none(liveUpdate: true), animateVisibleOnly: true)
            guard self.model.merge(with: change), self.phase3435 == 2, self.model.count == count - 1,
                  self.model.item(stableId: id) == nil, self.list.realizedRowElement(key: key) == nil
                else { self.stop3435("merge") }
            Self.trace3435("merged")
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.45) { [weak self] in
                guard let self else { return Self.trace3435("detached") }
                guard self.model.item(stableId: id) == nil, self.list.realizedRowElement(key: key) == nil,
                      self.list.view.surface === surface, self.list.view.window != nil,
                      let sample = surface.departed3435, sample.count == 3,
                      abs(sample[0] - Double(shown.frame.height)) < 0.5 else { self.stop3435("draw") }
                let result: [String: Any] = ["clip": clip, "full": Double(full), "shown": Double(shown.frame.height),
                                             "frame": sample[0], "picture": sample[1], "opacity": sample[2]]
                guard let data = try? JSONSerialization.data(withJSONObject: result, options: .sortedKeys)
                    else { self.stop3435("encoding") }
                let event = Data("row-3435-observed ".utf8) + data + Data([10])
                guard let home = ProcessInfo.processInfo.environment["HOME"] else { self.stop3435("witness") }
                do {
                    try event.write(to: URL(fileURLWithPath: home).appendingPathComponent("observed3435"), options: .withoutOverwriting)
                } catch {
                    self.stop3435("witness")
                }
                Self.trace3435("emitted")
                FileHandle.standardError.write(event)
                exit(0)
            }
        }
    }
    #endif
