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
