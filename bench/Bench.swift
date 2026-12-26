
import Foundation
import Dispatch
import PathRaster

@main struct Bench {
    static func read(_ filename: String) throws -> [UInt8] {
        Array(try Data(contentsOf: URL(fileURLWithPath: filename)))
    }
    @inline(never)
    static func load(_ input: [UInt8], draw: Bool) -> Int {
        let face = OpenTypeFormulaFont(input)!
        var result = Int(face.glyph(named: "summation"))
        if draw {
            var steps = 0
            for g in UInt16(0)..<3515 {
                let path = face.outline(of: g, steps: &steps)!
                result += path.count
            }
            result += steps
        }
        return result
    }
    @inline(never)
    static func pdf(_ bytes: [UInt8]) -> Int {
        let budget = PDFBudget(PDFBudget.page, isCancelled: { false })
        let face = PDFCompactFont(FontBytes(bytes), budget)!
        let glyph = face.isKeyed ? face.glyph(keyed: 5)! : face.glyph(named: "A")!
        let path = face.outline(glyph)
        precondition(!path.isEmpty)
        return budget.left + path[0].points.count
    }
    static func crosscheck(_ otf: [UInt8], _ compact: [UInt8]) -> Int {
        var clipped = compact
        clipped[57] = 255
        func points(_ bytes: [UInt8]) -> [[PDFPoint]] {
            let budget = PDFBudget(PDFBudget.page, isCancelled: { false })
            let face = PDFCompactFont(FontBytes(bytes),budget)!
            return face.outline(face.glyph(named:"A")!).map(\.points)
        }
        precondition(!points(clipped).isEmpty && points(clipped) == points(compact))
        let face = OpenTypeFormulaFont(otf)!
        precondition(face.glyph(named: "summation") == 2294)
        var sum = 0, steps = 0, advance = 0
        func mix(_ n: Int) { sum = (sum &* 1000003) ^ n }
        func point(_ p: CGPoint) {
            mix(Int(truncatingIfNeeded: Double(p.x).bitPattern))
            mix(Int(truncatingIfNeeded: Double(p.y).bitPattern))
        }
        var names = Data()
        for g in UInt16(0)..<3515 {
            let name = face.name(of: g)
            names.append(contentsOf: "\(g) \(face.glyph(named:name)) \(name.utf8.count) ".utf8)
            names.append(contentsOf: name.utf8)
            names.append(10)
            let metrics = face.metrics(of: g, size: 1000)
            precondition(face.glyph(named: face.name(of: g)) == g)
            point(metrics.bounds.origin)
            point(CGPoint(x: metrics.bounds.width, y: metrics.bounds.height))
            advance += Int(metrics.advance)
            mix(Int(metrics.advance))
            for el in face.outline(of: g, steps: &steps)! {
                switch el {
                case let .move(p): mix(1); point(p)
                case let .line(p): mix(2); point(p)
                case let .curve(x,y,z): mix(3); point(x); point(y); point(z)
                }
            }
        }
        precondition(advance == 2639662)
        try! names.write(to: URL(fileURLWithPath: CommandLine.arguments[2] + "/glyphs.bin"))
        return sum
    }
    static func main() throws {
        let otf = try read(CommandLine.arguments[1]), compact = try read("compact.bin"), keyed = try read("keyed.bin")
        let reference = crosscheck(otf,compact)
        while readLine() != nil {
            var total = 0
            let begin = DispatchTime.now().uptimeNanoseconds
            for _ in 0..<8 { total += load(otf, draw:false) }
            let parsed = DispatchTime.now().uptimeNanoseconds
            for _ in 0..<4 { total += load(otf, draw:true) }
            let drawn = DispatchTime.now().uptimeNanoseconds
            for _ in 0..<2500 {
                total += pdf(compact)
                total += pdf(keyed)
            }
            let end = DispatchTime.now().uptimeNanoseconds
            let line = "\(parsed-begin) \(drawn-parsed) \(end-drawn) \(total) \(reference)\n"
            FileHandle.standardOutput.write(Data(line.utf8))
        }
    }
}
