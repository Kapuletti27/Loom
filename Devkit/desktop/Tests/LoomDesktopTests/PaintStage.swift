@testable import LoomDesktop
@testable import LoomRenderer
import LoomCompiler
import LoomCore
import XCTest

final class PaintStage {

    let session: LoomLayoutSession
    let painter: Painter
    let size: CGSize
    var before: ((Double) -> Void)?

    init(_ source: String, _ size: CGSize = CGSize(width: 200, height: 160), theme: String = "Day") throws {
        let images = try Images(icons: nil, media: nil), type = Typesetter(palette: try Palette(file: nil, name: theme), images: images)
        session = LoomLayoutSession(document: try LoomCompiler.compile(source), measurer: type)
        painter = Painter(type: type, images: images, document: session.runtime.document)
        painter.isActive = { true }
        self.size = size
    }

    func frame(_ time: Double) -> Double? {
        before?(time)
        painter.time = time
        return painter.paint(session.layout(in: size), size: size, background: painter.palette.ink(.token("background"), "background"))
    }

    func shot(_ times: Double...) throws -> Data {
        var times = times.isEmpty ? [0] : times
        return try paintedData(size) { _ in
            times.forEach { _ = self.frame($0) }
            times.removeFirst(times.count - 1)
        }
    }
}
