from pathlib import Path
import sys

source = Path("packages/TelegramHelpers/Sources/TelegramHelpers/OfflineAccountSeed.swift")
text = source.read_text(encoding="utf-8")
last = '        Item(id: 9_104, fixture: "round.mp4")'
audio = '            case "audio.m4a":'
if text.count(last) != 1 or text.count(audio) != 1 or "9_105" in text or "ReportApril.rtf" in text:
    sys.exit("Seed is not the pinned sample layout")
text = text.replace(last, last + ',\n        Item(id: 9_105, fixture: "ReportApril.rtf")')
text = text.replace(audio, '''            case "ReportApril.rtf":
                add("", media: [file(item, mimeType: "application/rtf", size: size(item.fixture), attributes: [.FileName(fileName: item.fixture)])], tags: [.file], incoming: true)
''' + audio)
source.write_text(text, encoding="utf-8")


# Disposable runner checkout only. Send the same row event in both builds.
# The production patch and the public app build have no test control channel.
source = Path("packages/ChatUI/Sources/ChatUI/Compact/ChatLoomDrawnAudioLive.swift")
text = source.read_text(encoding="utf-8")
anchor = "        live.attachPlayer()\n    }"
if text.count(anchor) != 1 or 'tapEvent = "chatAudio"' not in text or 'case "button"' not in text:
    sys.exit("Unexpected chat attachment event dispatcher")
text = text.replace(anchor, '''        live.attachPlayer()
        #if DEBUG && os(Linux)
        if CommandLine.arguments.contains("--sample"),
           let path = ProcessInfo.processInfo.environment["RTF_SAMPLE_CONTROL"] {
            live.waitForSampleAttachment(path)
        }
        #endif
    }

    #if DEBUG && os(Linux)
    private func waitForSampleAttachment(_ path: String) {
        let files = FileManager.default
        guard !files.fileExists(atPath: path + "/sent") else { return }
        var delay = 1.0
        let candidates = tracked.values.filter {
            $0.kind == .file && $0.file.fileId.id == 9_105 && $0.file.fileName == "ReportApril.rtf"
        }
        if candidates.count == 1, let entry = candidates.first, let view = root,
           owner?.realizedKeys.contains(entry.key) == true, isCurrent(entry),
           resourceStates[ResourceKey(message: entry.message.id, resource: entry.file.resource.id)]?.status == .Local {
            if !files.fileExists(atPath: path + "/ready") {
                _ = files.createFile(atPath: path + "/ready", contents: Data(entry.id.utf8))
                delay = 120.0
            } else if files.fileExists(atPath: path + "/open"), let emit = view.onEmit {
                emit(Self.tapEvent, [.string(entry.id), .string("button")])
                _ = files.createFile(atPath: path + "/sent", contents: Data(entry.id.utf8))
                return
            }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) { [weak self] in
            self?.waitForSampleAttachment(path)
        }
    }
    #endif''')
source.write_text(text, encoding="utf-8")
