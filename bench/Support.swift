// TelegramMessenger/telegram-macos @ f7de875824f834feaa1493349f426eeb0ac2ae88
// Dependencies of the CFF and formula consumers only. Shapes from PDFFile and PDFCanvas.
// Excludes PlatformFormulaFont.raster, which depends on image services outside this check.
// PDFCanvas.swift
import Foundation
import PathRaster

struct PDFContour {
    var points: [PDFPoint]
    var isClosed = false

    init(_ start: PDFPoint) { points = [start] }
    init(points: [PDFPoint], isClosed: Bool) { (self.points, self.isClosed) = (points, isClosed) }

    mutating func line(to end: PDFPoint) {
        let start = points[points.count - 1]
        let step: PDFPoint = (end - start) / 3
        points.append(start + step)
        points.append(end - step)
        points.append(end)
    }

    func flat(_ matrix: PDFMatrix, tolerance: Double, _ room: inout Int) -> PathLine {
        var from = matrix(points[0]), path = PathLine(from)
        for index in stride(from: 1, to: points.count - 2, by: 3) where room > 0 {
            let end = matrix(points[index + 2]), bend = PathBend(from, matrix(points[index]), matrix(points[index + 1]), end, tolerance: tolerance)
            room -= bend.parts
            path.add(bend)
            from = end
        }
        path.isClosed = isClosed
        return path
    }
}


// PDFFile.swift
typealias PDFPoint = SIMD2<Double>

struct PDFMatrix: Equatable {
    var a = 1.0, b = 0.0, c = 0.0, d = 1.0, x = 0.0, y = 0.0

    init(_ a: Double = 1, _ b: Double = 0, _ c: Double = 0, _ d: Double = 1, _ x: Double = 0, _ y: Double = 0) {
        (self.a, self.b, self.c, self.d, self.x, self.y) = (a, b, c, d, x, y)
    }

    init(_ values: [Double]) { self.init(values[0], values[1], values[2], values[3], values[4], values[5]) }

    var determinant: Double { a * d - b * c }
    var scale: Double { abs(determinant).squareRoot() }

    var inverse: PDFMatrix? {
        let size = determinant
        guard size.isFinite, abs(size) > 1e-18 else { return nil }
        return PDFMatrix(d / size, -b / size, -c / size, a / size, (c * y - d * x) / size, (b * x - a * y) / size)
    }

    func callAsFunction(_ point: PDFPoint) -> PDFPoint { PDFPoint(a * point.x + c * point.y + x, b * point.x + d * point.y + y) }

    func turned(_ point: PDFPoint) -> PDFPoint { PDFPoint(a * point.x + c * point.y, b * point.x + d * point.y) }

    static func * (first: PDFMatrix, second: PDFMatrix) -> PDFMatrix {
        let origin = second(PDFPoint(first.x, first.y))
        return PDFMatrix(first.a * second.a + first.b * second.c, first.a * second.b + first.b * second.d,
                         first.c * second.a + first.d * second.c, first.c * second.b + first.d * second.d, origin.x, origin.y)
    }
}

// PDFBudget.swift
enum PDFCheck {
    static let largest = 1 << 40

    static func whole(_ value: Double, _ range: ClosedRange<Int>) -> Int? {
        let value = value.rounded(.towardZero)
        return value >= Double(range.lowerBound) && value <= Double(range.upperBound) ? Int(value) : nil
    }

    static func nearest(_ value: Double, _ range: ClosedRange<Int>) -> Int {
        guard value > Double(range.lowerBound) else { return range.lowerBound }
        return value < Double(range.upperBound) ? Int(value) : range.upperBound
    }

    static func product(_ first: Int, _ others: Int..., most: Int) -> Int? {
        var result = first
        for other in others {
            let (next, isOver) = result.multipliedReportingOverflow(by: other)
            guard !isOver, next <= most else { return nil }
            result = next
        }
        return (0 ... most).contains(result) ? result : nil
    }
}

final class PDFBudget {
    static let page = 1 << 31, mostHeld = 512 << 20
    private static let step = 1 << 22

    private let isCancelled: () -> Bool
    private var held = 0, nextLook: Int
    private(set) var left: Int, data = 512 << 20
    private(set) var isStopped = false
    var isSpent: Bool { left <= 0 }

    init(_ work: Int, isCancelled: @escaping () -> Bool) { (left, nextLook, self.isCancelled) = (work, work, isCancelled) }

    @discardableResult
    func spend(_ amount: Int, _ times: Int = 1) -> Bool {
        let (cost, isOver) = amount.multipliedReportingOverflow(by: times)
        left = isOver || cost >= left ? 0 : left - max(0, cost)
        if left <= nextLook, !isSpent {
            nextLook = left - Self.step
            if isCancelled() { (left, isStopped) = (0, true) }
        }
        return !isSpent
    }

    func take(_ count: Int) -> Bool {
        guard count <= data else { return false }
        data -= count
        return spend(count)
    }

    func hold(_ count: Int) -> PDFHold? {
        guard count >= 0, count <= Self.mostHeld - held else { return nil }
        held += count
        return PDFHold(count, self)
    }

    fileprivate func free(_ count: Int) { held -= count }
}

final class PDFHold {
    private let count: Int, budget: PDFBudget
    fileprivate init(_ count: Int, _ budget: PDFBudget) { (self.count, self.budget) = (count, budget) }
    deinit { budget.free(count) }
}

// PlatformFormula.swift
import Foundation

public struct PlatformGlyphMetrics {
    public let advance: CGFloat
    public let bounds: CGRect

    public init(advance: CGFloat, bounds: CGRect) {
        self.advance = advance
        self.bounds = bounds
    }
}

public protocol PlatformFormulaFont: AnyObject {
    var unitsPerEm: Int { get }
    func glyph(named name: String) -> UInt16
    func name(of glyph: UInt16) -> String
    func glyph(for character: Character) -> UInt16
    func metrics(of glyph: UInt16, size: CGFloat) -> PlatformGlyphMetrics
    func metrics(of text: String, size: CGFloat) -> PlatformGlyphMetrics
}

public protocol PlatformFormulaFonts: AnyObject {
    func font(contentsOf url: URL) -> PlatformFormulaFont?
}

public enum PlatformFormulaMark: Equatable {
    case glyphs([UInt16], offsets: [CGPoint], size: CGFloat, stretch: CGFloat, at: CGPoint)
    case text(String, size: CGFloat, at: CGPoint, origin: CGPoint)
    case line(from: CGPoint, to: CGPoint, thickness: CGFloat, round: Bool)

    public static func == (lhs: Self, rhs: Self) -> Bool {
        switch (lhs, rhs) {
        case let (.glyphs(a, offsets, size, stretch, at), .glyphs(b, otherOffsets, otherSize, otherStretch, otherAt)):
            return a == b && size == otherSize && stretch == otherStretch && NSEqualPoints(at, otherAt) && offsets.elementsEqual(otherOffsets, by: NSEqualPoints)
        case let (.text(a, size, at, origin), .text(b, otherSize, otherAt, otherOrigin)):
            return a == b && size == otherSize && NSEqualPoints(at, otherAt) && NSEqualPoints(origin, otherOrigin)
        case let (.line(from, to, width, round), .line(otherFrom, otherTo, otherWidth, otherRound)):
            return width == otherWidth && round == otherRound && NSEqualPoints(from, otherFrom) && NSEqualPoints(to, otherTo)
        default: return false
        }
    }
}

public struct PlatformFormulaDrawing {
    public let font: PlatformFormulaFont
    public let size: CGSize
    public let marks: [PlatformFormulaMark]

    public init(font: PlatformFormulaFont, size: CGSize, marks: [PlatformFormulaMark]) {
        self.font = font
        self.size = size
        self.marks = marks
    }
}

// PlatformGeometry.swift
import Foundation

extension CGRect {
    static let missing = NSMakeRect(.infinity, .infinity, 0, 0)
    static let unbounded: CGRect = {
        let side = CGFloat.greatestFiniteMagnitude
        return NSMakeRect(-side / 2, -side / 2, side, side)
    }()

    var isMissing: Bool { origin.x == .infinity || origin.y == .infinity }
    var isUnbounded: Bool { NSEqualRects(self, .unbounded) }
    public var normalized: CGRect {
        if isMissing { return .missing }
        return NSMakeRect(origin.x + min(0, size.width), origin.y + min(0, size.height), abs(size.width), abs(size.height))
    }

    public func covers(_ point: CGPoint) -> Bool {
        point.x >= origin.x && point.y >= origin.y && point.x < NSMaxX(self) && point.y < NSMaxY(self)
    }

    func combined(with other: CGRect) -> CGRect {
        if isMissing { return other }
        if other.isMissing { return self }
        let a = normalized, b = other.normalized
        let x = min(a.origin.x, b.origin.x), y = min(a.origin.y, b.origin.y)
        return NSMakeRect(x, y, max(NSMaxX(a), NSMaxX(b)) - x, max(NSMaxY(a), NSMaxY(b)) - y)
    }

    func clipped(to other: CGRect) -> CGRect {
        if isMissing || other.isMissing { return .missing }
        let a = normalized, b = other.normalized
        let x = max(a.origin.x, b.origin.x), y = max(a.origin.y, b.origin.y)
        let w = min(NSMaxX(a), NSMaxX(b)) - x, h = min(NSMaxY(a), NSMaxY(b)) - y
        return w < 0 || h < 0 ? .missing : NSMakeRect(x, y, w, h)
    }
}

extension Optional where Wrapped == CGRect {
    public func matches(_ other: CGRect?) -> Bool {
        switch (self, other) {
        case (nil, nil): return true
        case let (a?, b?): return NSEqualRects(a, b)
        default: return false
        }
    }
}

extension Optional where Wrapped == CGPoint {
    public func matches(_ other: CGPoint?) -> Bool {
        switch (self, other) {
        case (nil, nil): return true
        case let (a?, b?): return NSEqualPoints(a, b)
        default: return false
        }
    }
}
