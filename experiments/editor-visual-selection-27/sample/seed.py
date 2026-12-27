from pathlib import Path

source = Path("packages/ChatInputPanel/Sources/ChatInputPanel/ChatInputView.swift")
text = source.read_text(encoding="utf8")
anchor = """        chatInteraction.reloadRichTextDraft()
        bindIncomingTypingDraft(for: chatInteraction.chatLocation, animated: false)
    }"""
assert text.count(anchor) == 1
source.write_text(text.replace(anchor, anchor[:-5] + r"""        #if os(Linux)
        if let directory = ProcessInfo.processInfo.environment["LOOM_EDGE_SAMPLE"],
           CommandLine.arguments.contains("--sample"),
           chatInteraction.peerId.toInt64() == 7_770_002 {
            watchEdgeSample(directory, remaining: 1200)
        }
        #endif
    }

    #if os(Linux)
    private func watchEdgeSample(_ directory: String, remaining: Int, delay: Double = 0.25) {
        guard remaining > 0 else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) { [weak self] in
            guard let self, self.chatInteraction.peerId.toInt64() == 7_770_002 else { return }
            let input = self.textView
            var next = 0.25
            defer { self.watchEdgeSample(directory, remaining: remaining - 1, delay: next) }
            guard self.window != nil, input.editorWindow != nil, input.isEditable,
                  self.chatInteraction.mode == .history, self.container.richDraftPreview == nil else { return }
            let fm = FileManager.default
            let ready = directory + "/ready"
            if !fm.fileExists(atPath: ready) {
                guard input.editorString.isEmpty else { return }
                if fm.createFile(atPath: ready, contents: Data("composer".utf8)) { next = 131.0 }
                return
            }
            let request = directory + "/request"
            guard let data = fm.contents(atPath: request), let action = String(data: data, encoding: .utf8) else { return }
            do { try fm.removeItem(atPath: request) } catch { return }
            switch action {
            case "ltr", "rtl":
                _ = input.focus()
                input.select(NSRange(location: 0, length: input.editorString.utf16.count))
                input.typeText(action == "ltr" ? "A אבגד B" : "א abcd ב")
            case "select":
                _ = input.focus()
                input.select(NSRange(location: 3, length: 2))
            case "read":
                break
            default:
                return
            }
            let range = input.selectedRange
            let report: [String: Any] = ["text": input.editorString, "position": range.location, "length": range.length]
            if let bytes = try? JSONSerialization.data(withJSONObject: report) {
                try? bytes.write(to: URL(fileURLWithPath: directory + "/response"), options: .atomic)
            }
        }
    }
    #endif"""),encoding="utf8")
