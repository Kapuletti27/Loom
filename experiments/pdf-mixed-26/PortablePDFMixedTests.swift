import Foundation
import XCTest
@testable import PlatformServices

final class PortablePDFMixedTests: XCTestCase {
    private final class Fonts: PlatformFonts {
        let file: PlatformFontFile
        let fallback: PlatformFontFile?
        private(set) var lookups = 0

        init(_ path: String, fallback: String? = nil) {
            file = PlatformFontFile(path: path, face: 0)
            self.fallback = fallback.map { PlatformFontFile(path: $0, face: 0) }
        }

        func typeface(named name: String?, size: CGFloat) -> PlatformTypeface {
            lookups += 1
            return Platform.headless().fonts.typeface(named: name, size: size)
        }

        func fontFile(for font: PlatformPDFFont) -> PlatformFontFile? {
            lookups += 1
            return file
        }

        func fontFile(containing scalar: Unicode.Scalar, for font: PlatformPDFFont) -> PlatformFontFile? {
            lookups += 1
            return fallback
        }
    }

    private func checkedFont(_ path: String, covering text: String) throws -> String {
        let normalized = path.replacingOccurrences(of: "\\", with: "/")
        let absolute = normalized.hasPrefix("/") || normalized.dropFirst().hasPrefix(":/")
        guard absolute, !normalized.hasPrefix("//"), !path.contains("\0"),
              ["ttf", "ttc"].contains((normalized as NSString).pathExtension.lowercased()) else {
            throw NSError(domain: "PDF_MIXED_FONT requires a local absolute TTF or TTC path", code: 1)
        }
        let face = try XCTUnwrap(InstalledFonts.faces(path).first, "Cannot read font face 0")
        let typeface = try XCTUnwrap(PortablePDFTypeface(face), "Cannot embed font face 0")
        let missing = text.unicodeScalars.filter { (typeface.font.glyph(of: $0) ?? 0) == 0 }
        return try XCTUnwrap(missing.isEmpty ? typeface.name : nil, "Missing glyphs in \(typeface.name): \(missing)")
    }

    private func checkPDF(_ pdf: Data, font: String) throws {
        XCTAssertTrue(pdf.starts(with: "%PDF-1.7".utf8))
        XCTAssertTrue(pdf.suffix(6).elementsEqual("%%EOF\n".utf8))
        for key in ["/Type /Page /Parent", "/FontFile2 ", "/ToUnicode ", "+\(font) "] {
            XCTAssertNotNil(pdf.range(of: Data(key.utf8)), key)
        }
        let tail = String(decoding: pdf.suffix(128), as: UTF8.self)
        let marker = try XCTUnwrap(tail.range(of: "startxref\n", options: .backwards))
        let offset = try XCTUnwrap(Int(tail[marker.upperBound...].prefix { $0.isNumber }))
        let table = try XCTUnwrap(pdf.indices.contains(offset) ? pdf[offset...] : nil)
        XCTAssertTrue(table.starts(with: "xref\n".utf8))
    }

    func testMixedScripts() throws {
        let environment = ProcessInfo.processInfo.environment
        let main = try XCTUnwrap(environment["PDF_MIXED_FONT"], "Set PDF_MIXED_FONT to a local TrueType font")
        let layout = PlatformPDFLayout(page: CGSize(width: 612, height: 792), margin: 36, maximumPages: 1, maximumBytes: 1 << 24)
        XCTAssertTrue(layout.isValid)
        let files = PlatformRegularFiles()
        func document(_ text: String, _ fonts: Fonts) -> Data? {
            PortablePDF.document(of: NSAttributedString(string: text), layout: layout, fonts: fonts, files: files)
        }
        func control(_ text: String, path: String) throws {
            let name = try checkedFont(path, covering: text)
            let fonts = Fonts(path)
            XCTAssertFalse(PortablePDF.needsShaping(text))
            let pdf = try XCTUnwrap(document(text, fonts), text)
            XCTAssertGreaterThan(fonts.lookups, 0)
            try checkPDF(pdf, font: name)
            print("control \(text) font=\(name) bytes=\(pdf.count) lookups=\(fonts.lookups)")
        }
        let english = "Telegram Hello"
        try control(english, path: main)
        try control("Telegram Привет", path: main)
        for (script, word) in [("ARABIC", "مرحبا"), ("HEBREW", "שלום"), ("DEVANAGARI", "नमस्ते"), ("THAI", "สวัสดี")] {
            let path = environment["PDF_MIXED_\(script)_FONT"] ?? main
            let text = "Telegram " + word
            let name = try checkedFont(path, covering: word)
            let fonts = Fonts(main, fallback: path)
            XCTAssertLessThanOrEqual(text.utf16.count, PortablePDF.maximumTextUnits)
            XCTAssertTrue(PortablePDF.needsShaping(text), script)
            let pdf = document(text, fonts)
            XCTAssertNil(pdf, script)
            XCTAssertEqual(fonts.lookups, 0, script)
            print("\(script) font=\(name) fallbackGlyphsChecked=true nil=\(pdf == nil) lookups=\(fonts.lookups)")
        }
    }
}
