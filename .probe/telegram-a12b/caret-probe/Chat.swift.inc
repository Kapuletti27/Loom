    #if os(Linux) && DEBUG
    private var token3428: NSObjectProtocol?
    private var phase3428 = 0
    private weak var editor3428: LoomTypesetEditor?
    private weak var host3428: AnyObject?

    private func watch3428() {
        let env = ProcessInfo.processInfo.environment
        guard env["LOCAL_PROBE_3428"] == "1", let home = env["HOME"],
              env["TG_OFFLINE_SEED_ONLINE"] == nil else { return }
        FileHandle.standardError.write(Data("probe3428-stage view\n".utf8))
        guard chatInteraction.peerId.toInt64() == 7_770_002 else { return }
        FileHandle.standardError.write(Data("probe3428-stage peer\n".utf8))
        let args = ["--root", home + "/profile", "--sample", home + "/empty",
                    "--open", "chat.screen", "--peer", "7770002", "--day"]
        guard CommandLine.arguments.dropFirst().starts(with: args),
              CommandLine.arguments.suffix(2).elementsEqual(["--shot", home + "/end.png"]) else { return }
        token3428 = NotificationCenter.default.addObserver(forName: Notification.Name("Loom.Local3428"),
                                                           object: nil, queue: nil) { [weak self] notification in
            guard let self, let replies = notification.object as? NSMutableArray,
                  let request = replies.firstObject as? String else { return }
            replies.add(self.reply3428(request))
        }
        FileHandle.standardError.write(Data("probe3428-stage armed\n".utf8))
    }

    private func reply3428(_ request: String) -> String {
        func fail(_ reason: String) -> String {
            FileHandle.standardError.write(Data("probe3428-failure \(phase3428) \(reason)\n".utf8))
            return "invalid"
        }
        guard chatInteraction.peerId.toInt64() == 7_770_002, chatInteraction.mode == .history,
              chatInteraction.presentation.state == .normal, !isTranscribing,
              container.richDraftPreview == nil, let window, textView.isEditable, !textView.hasMarkedText,
              let surface = textView.responder as? LoomView, surface.handlerWindow === window,
              let host = surface.window, host.isKeyWindow, host.isVisible, !surface.isHiddenOrHasHiddenAncestor,
              let editor = surface.documentTextInput as? LoomTypesetEditor else {
            return request == "begin" ? "pending" : fail("context")
        }
        if request == "begin" {
            guard phase3428 == 0, editor3428 == nil, host3428 == nil else { return fail("identity") }
            guard textView.editorString.isEmpty, chatInteraction.presentation.effectiveInput.inputText.isEmpty else { return fail("draft") }
            editor3428 = editor
            host3428 = host
            return "ok"
        }
        guard editor === editor3428, host === host3428 else { return fail("identity") }
        if phase3428 != 0 && window.focusTarget !== textView.responder { return fail("focus") }
        switch request {
        case "check": return phase3428 < 7 ? "ok" : fail("context")
        case "input": return (2...6).contains(phase3428) ? "ok" : fail("context")
        case "finish": return phase3428 == 7 ? "ok" : fail("context")
        case "read": break
        default: return fail("context")
        }
        if phase3428 == 0 {
            guard textView.editorString.isEmpty else { return fail("draft") }
            if window.focusTarget !== textView.responder { _ = textView.focus() }
            phase3428 = 1
            FileHandle.standardError.write(Data("probe3428-stage first\n".utf8))
            return "ok"
        }
        let value = textView.editorString
        let corpus = ["", "abc x\nabc שלום def", "abc x\nabc שלוםq def", "abc x\nabc שלום qdef",
                      "abc x\nabc שלוqם def", "abc qdef", "abc qם def"]
        guard let code = corpus.firstIndex(of: value) else { return fail("text") }
        let state = editor.accessibility, selection = textView.selectedRange
        guard state.value == value, editor.selection == selection, state.selection == selection,
              NSMaxRange(selection) <= value.utf16.count, state.caret <= value.utf16.count,
              state.caret >= 0, state.selectedText == (value as NSString).substring(with: selection) else {
            return fail("identity")
        }
        let rect = editor.caretRect(at: state.caret)
        let model = chatInteraction.presentation.effectiveInput.inputText == value
        let sample: [String: Any] = [
            "phase": phase3428, "text": code, "head": state.caret, "anchor": state.anchor,
            "start": selection.location, "count": selection.length, "lines": state.lines.count,
            "x": Double(rect.minX), "y": Double(rect.minY), "model": model
        ]
        guard let data = try? JSONSerialization.data(withJSONObject: sample, options: [.sortedKeys]),
              let line = String(data: data, encoding: .utf8) else { return fail("format") }
        FileHandle.standardError.write(Data("probe3428-sample \(line)\n".utf8))
        phase3428 += 1
        return "ok"
    }
    #endif
