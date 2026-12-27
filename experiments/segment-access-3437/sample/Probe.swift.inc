
#if DEBUG && os(Linux)
extension Screen {
    @_spi(Loom3437Probe)
    public func sampleSegment3437() -> Element? {
        guard let value = runtime.value(of: "data"), case let .record(fields) = value,
              fields["title"]?.asString == "Sample storage" else { return nil }
        let matches = accessNodes().filter {
            $0.screen === self && $0.element.kind == .segments && $0.role == .radioButton
                && LoomSegmentOption.read($0.element.style.steps).map(\.id) == ["peers", "media", "files"]
        }
        guard matches.count == 3, let first = matches.first?.element,
              matches.allSatisfy({ $0.element === first }) else { return nil }
        return first
    }

    @_spi(Loom3437Probe)
    public func prepareSegment3437(_ element: Element) -> (() -> ([String: Any], () -> String?)?)? {
        func tabs() -> [Access.Node] {
            accessNodes().filter {
                $0.element === element && $0.role == .radioButton && $0.enabled
                    && $0.allowed.contains(.press) && !$0.frame.isEmpty
            }
        }
        let before = LoomSegmentOption.read(element.style.steps).map(\.id), old = tabs()
        let initial = runtime.value(of: "tab")?.asString
        let keys = Set(old.map { Described(id: $0.id, part: $0.part) })
        guard before == ["peers", "media", "files"], old.count == 3, keys.count == 3,
              old.map(\.on) == [true, false, false], initial == "peers",
              let value = runtime.value(of: "data"), case let .record(fields) = value,
              fields["title"]?.asString == "Sample storage" else { return nil }
        let key = Described(id: old[1].id, part: old[1].part)
        let replacement = LoomJSON.decodeUTF8(Data("""
        __DATA_AFTER__
        """.utf8), maxBytes: 4096, maxNodes: 100)
        guard let replacement else { return nil }
        change(0) { $0.set("data", replacement) }
        return { [weak self] in
            guard let self, self.runtime.value(of: "tab")?.asString == "peers" else { return nil }
            let after = LoomSegmentOption.read(element.style.steps).map(\.id), current = tabs()
            guard after == ["peers", "files"], current.count == 2, current.map(\.on) == [true, false] else { return nil }
            let next = Described(id: current[1].id, part: current[1].part)
            let original = self.described
            defer { self.described = original }
            self.described = Dictionary(current.map { (Described(id: $0.id, part: $0.part), $0) }, uniquingKeysWith: { first, _ in first })
            guard self.described.count == 2 else { return nil }
            self.perform(key.id, part: key.part, action: Access.Action.press.rawValue, value: .nan, text: "")
            guard let stale = self.runtime.value(of: "tab")?.asString else { return nil }
            let proof: [String: Any] = ["before": before, "after": after, "same_element": true, "reused_key": key == next,
                                        "initial_tab": "peers", "after_stale": stale]
            return (proof, { [weak self] in
                guard let self else { return nil }
                let freshNodes = tabs()
                guard freshNodes.count == 2, LoomSegmentOption.read(element.style.steps).map(\.id) == ["peers", "files"] else { return nil }
                let stable = self.runtime.value(of: "tab")?.asString
                guard stable == stale, stale == "peers" || stale == "files" else { return nil }
                let live = freshNodes[stale == "files" ? 0 : 1]
                let freshKey = Described(id: live.id, part: live.part), prior = self.described
                defer { self.described = prior }
                self.described = [freshKey: live]
                self.perform(freshKey.id, part: freshKey.part, action: Access.Action.press.rawValue, value: .nan, text: "")
                return self.runtime.value(of: "tab")?.asString
            })
        }
    }
}
#endif
