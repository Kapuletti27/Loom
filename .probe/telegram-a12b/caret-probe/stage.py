"""Read two pinned files, render identical diagnostic hooks for either side in memory."""
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLIENT = "a12b576316b31f77e4b8670e3c0385fdd161de5f"
PIN = "8b1e4142494e75168c4ed4ce01cc195707738e2b"
BASE = "e074c34cb0e608495b3f0fa0d5ba507f043a4760"
PATCH = "c0eca113a76a4b4eec7476fa6742f567e3f86544f227ddc94fcdeca9894ce2b9"
SWIFT = "daa313eb03166470cebafc2db1b6c0201d846438e7fcb0e940988c6d4258e3f4"
CHAT = "packages/ChatInputPanel/Sources/ChatInputPanel/ChatInputView.swift"
WINDOW = "packages/Loom/Devkit/desktop/Sources/LoomDesktop/Window.swift"
LOOM = "packages/Loom"
ORIGINALS = {CHAT: "1d9c65837fc5b74f974f12553ca4350d2ec959d2", WINDOW: "ef88069170d3fe142d268d135b1feb38fb65c7f2"}
DEPENDENCIES = {
    "packages/TelegramHost/Sources/TelegramDesktop/main.swift": "0c6e373b50d6302c426600919855e049d7658996",
    "packages/TelegramHost/Sources/TelegramStart/StartApp.swift": "b350d704804bda17e3fa96241123ce40d016b968",
    "packages/TelegramHelpers/Sources/TelegramHelpers/OfflineAccountSeed.swift": "e1897d8c604a57ac84c74e4b1a738034a87b1e87",
    "packages/ChatInputPanel/Sources/ChatInputPanel/ChatInputDocumentComposer.swift": "d3c4772e8fcb7b5d598198e58251809029423056",
    "packages/InputView/Sources/InputView/ChatInputTextView.swift": "f26d97db698f43537754a20cd8631db3ea8432da",
    "packages/InputTextView/Sources/InputTextView/UIInputView.swift": "fb3c65694bf293de14ee1818520cc66a3e5c9aeb",
    "packages/SharedCore/Sources/LoomSignalBridge/Portable/PortableTextEditor.swift": "78e563d932fbe54bf8a5a7fa45017f4ed6cf3ca3",
    "packages/ChatUI/Sources/ChatUI/ChatController+WindowHandlers.swift": "66206c497db4c0eb02a7444ff5247a3e93e44382",
    "packages/ChatUI/Sources/ChatUI/Loom/chat.window-input.loom": "b208e7f4cfc6d05e36379a64b62d2aa4ca61f436",
    "packages/TelegramHost/build.py": "fce04f361bc594839774aa5e1689dc7cdde34ca4",
    "packages/TelegramHost/Package.swift": "4286359ecc877d0554193b845b84f1af81afa683",
}

def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def blob(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def overlay(source, variant):
    require(variant in ("base", "fixed", "A", "B"), "wrong variant")
    chat, window = source[CHAT], source[WINDOW]
    require(type(chat) is bytes and type(window) is bytes, "raw LF bytes expected")
    inc = (HERE / "Chat.swift.inc").read_bytes()
    require(hashlib.sha256(inc).hexdigest() == SWIFT, "hook changed")
    require(blob(chat) == ORIGINALS[CHAT] and blob(window) == ORIGINALS[WINDOW], "wrong hook source")
    def after(src, key, extra):
        require(src.count(key) == 1, "ambiguous anchor")
        return src.replace(key, key + extra)

    chat = after(chat, b"public final class ChatInputView {\n", inc + b"\n")
    chat = after(chat, b"        bindIncomingTypingDraft(for: chatInteraction.chatLocation, animated: false)\n",
                 b"        #if os(Linux) && DEBUG\n        watch3428()\n        #endif\n")
    chat = after(chat, b"    deinit {\n", b"        #if os(Linux) && DEBUG\n"
                 b"        if let token3428 { NotificationCenter.default.removeObserver(token3428) }\n        #endif\n")
    window = after(window, b"            problem = nil\n", br"""            #if os(Linux) && DEBUG
            if probe3428 { writeProbe3428(Data("probe3428-stage capture\n".utf8)) }
            #endif
""")
    window = after(window, b"\n#if LOOM_CAPTURE\n", br"""
#if os(Linux) && DEBUG
private let probe3428: Bool = {
    let env = ProcessInfo.processInfo.environment
    guard env["LOCAL_PROBE_3428"] == "1", env["TG_OFFLINE_SEED_ONLINE"] == nil, let home = env["HOME"] else { return false }
    let prefix = ["--root", home + "/profile", "--sample", home + "/empty",
                  "--open", "chat.screen", "--peer", "7770002", "--day"]
    return CommandLine.arguments.dropFirst().starts(with: prefix)
        && CommandLine.arguments.suffix(2).elementsEqual(["--shot", home + "/end.png"])
}()

private func mark3428(_ word: String) {
    writeProbe3428(Data("probe3428-gate \(word)\n".utf8))
}

// Delivery is synchronous on the capture thread. No response object escapes this call.
private func ask3428(_ question: String) -> String {
    let replies = NSMutableArray()
    replies.add(question)
    NotificationCenter.default.post(name: Notification.Name("Loom.Local3428"), object: replies)
    if replies.count == 1 { return "absent" }
    guard replies.count == 2, let answer = replies[1] as? String else { return "multiple" }
    return answer
}

private func stop3428(_ cause: String, after index: Int) {
    mark3428(cause)
    Desktop.problem = Desktop.problem ?? Failure("sample composer not ready")
    if index + 1 < Desktop.steps.count { Desktop.steps.removeSubrange((index + 1)..<Desktop.steps.count) }
}

// true consumes this step. Only a verified key or commit reaches the original switch.
private func intercept3428(_ step: Options.Step, at index: Int) -> Bool {
    if index == 0 { writeProbe3428(Data("probe3428-stage begin\n".utf8)) }
    guard Desktop.problem == nil else { stop3428("host", after: index); return true }
    if case let .wait(seconds) = step {
        let initial = seconds == 12
        guard initial || seconds == 0.6 else { stop3428("wait-kind", after: index); return true }
        let delay = initial ? 0.2 : seconds
        Desktop.wait(delay, at: index)
        Desktop.pause?(delay)
        if initial {
            switch ask3428("begin") {
            case "ok": mark3428("ready")
            case "absent", "pending":
                if index < 119 {
                    mark3428("retry")
                    Desktop.steps.insert(step, at: index + 1)
                } else { stop3428("timeout", after: index) }
            case "multiple": stop3428("multiple", after: index)
            default: stop3428("invalid", after: index)
            }
        } else {
            guard ask3428("check") == "ok" else { stop3428("detached", after: index); return true }
            writeProbe3428(Data("probe3428-stage tick\n".utf8))
            if ask3428("read") != "ok" { stop3428("checkpoint", after: index) }
        }
        return true
    }
    guard ask3428("input") == "ok" else { stop3428("unfocused", after: index); return true }
    switch step {
    case .key: mark3428("key")
    case .commit: mark3428("commit")
    default: stop3428("unexpected", after: index); return true
    }
    return false
}
#endif
""")
    window = after(window, b"func perform(_ step: Options.Step, at index: Int) {\n", b"""    #if os(Linux) && DEBUG
    if probe3428 && intercept3428(step, at: index) { return }
    #endif
""")
    window = after(window, b"                    saveTree()\n", b"""                    #if os(Linux) && DEBUG
                    if probe3428 && Desktop.problem == nil {
                        if ask3428("finish") == "ok" { mark3428("done") }
                        else { stop3428("closed", after: Int(index)) }
                    }
                    #endif
""")
    hook = b'\n#if os(Linux) && DEBUG\nprivate func writeProbe3428(_ data: Data) {\n    let env = ProcessInfo.processInfo.environment\n    guard env["LOCAL_PROBE_3428"] == "1", env["TG_OFFLINE_SEED_ONLINE"] == nil,\n          let home = env["HOME"], let trace = FileHandle(forWritingAtPath: home + "/events3428") else { return }\n    defer { try? trace.close() }\n    do {\n        _ = try trace.seekToEnd()\n        try trace.write(contentsOf: data)\n    } catch {\n        FileHandle.standardError.write(Data("probe3428-trace-failed\\n".utf8))\n    }\n}\n#endif\n'
    return {CHAT: chat + hook, WINDOW: window + hook}
