"""Read two pinned files, render identical diagnostic hooks for either side in memory."""
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLIENT = "a12b576316b31f77e4b8670e3c0385fdd161de5f"
PIN = "8b1e4142494e75168c4ed4ce01cc195707738e2b"
BASE = "5c222adda12d070c1db48aa6eb65b62ca1d5fc55"
PATCH = "9ed638ae2e84f70e7ee43ee93e0742b57b671dca7c982b4b439596b2320e829b"
SWIFT = "7d9329661732765cfe6b7a296357f567305b477985313a53721fb050a3d8e566"
CHAT = "packages/ChatInputPanel/Sources/ChatInputPanel/ChatInputView.swift"
WINDOW = "packages/Loom/Devkit/desktop/Sources/LoomDesktop/Window.swift"
LOOM = "packages/Loom"
ORIGINALS = {CHAT: "1d9c65837fc5b74f974f12553ca4350d2ec959d2", WINDOW: "33370acf42f95194e72b9b19cd0cc409d22cd59c"}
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
    window = after(window, b"        Desktop.pause?(seconds)\n", b"""        #if os(Linux) && DEBUG
        if seconds < 2 && ProcessInfo.processInfo.environment["LOCAL_PROBE_3428"] == "1" {
            NotificationCenter.default.post(name: Notification.Name("Loom.Local3428"), object: nil)
        }
        #endif
""")
    return {CHAT: chat, WINDOW: window}
