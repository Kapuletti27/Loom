import Foundation
import LoomCore
import LoomGeometry

final class Trace: LoomPathSink {
    var verbs: [UInt8] = []
    var points: [CGPoint] = []

    func pathMove(_ point: CGPoint) { verbs.append(77); points.append(point) }
    func pathLine(_ point: CGPoint) { verbs.append(76); points.append(point) }
    func pathCurve(_ point: CGPoint, control1: CGPoint, control2: CGPoint) {
        verbs.append(67)
        points.append(control1)
        points.append(control2)
        points.append(point)
    }
    func pathQuad(_ point: CGPoint, control: CGPoint) {
        verbs.append(81)
        points.append(control)
        points.append(point)
    }
    func pathClose() { verbs.append(90) }
}

func encode<T: FixedWidthInteger>(_ values: [T]) -> String {
    values.map { String($0, radix: 16) }.joined(separator: ",")
}

func run(_ cases: [String]) {
    for (i, path) in cases.enumerated() {
        let trace = Trace()
        let valid = LoomPathData.parse(path, into: trace)
        let coords = trace.points.flatMap { [Double($0.x).bitPattern, Double($0.y).bitPattern] }
        print(i, "core", valid, encode(trace.verbs), encode(coords), separator: "|")
        let embedded = Array(("q1 2 3 4X" + path + "425L7 8").utf8)
        for variant in 0..<3 {
            var sink = PathSink(points: [], verbs: [], joins: variant == 0 ? nil : [])
            let limits = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 16, 21, 32, 101, 1024]
            let limit = variant == 2 ? limits[i % limits.count] : 400000
            let ok: Bool
            if variant == 0 {
                ok = sink.parse(path, maxPoints: limit)
            } else {
                sink.move(73.125, -24.75)
                sink.line(-3.0, 7.5)
                sink.joins?.insert(1)
                ok = sink.parse(bytes: embedded, range: 9..<(embedded.count - 7), maxPoints: limit)
            }
            let state = [sink.x, sink.y, sink.sx, sink.sy].map { $0.bitPattern }
            print(i, "compiler\(variant)", ok, encode(sink.verbs), encode(sink.points.map { $0.bitPattern }),
                  sink.joins.map { encode($0.sorted()) } ?? "nil", encode(state), separator: "|")
        }
    }
}

struct Entry: Decodable {
    let name: String
    let path: String
    let iterations: Int
}

@inline(never)
func consume(_ trace: Trace) -> UInt64 {
    UInt64(trace.points.count + trace.verbs.count) &+ Double(trace.points.last?.x ?? 0).bitPattern
}

@inline(never)
func consume(_ sink: PathSink) -> UInt64 {
    UInt64(sink.verbs.count + sink.points.count + (sink.joins?.count ?? 0)) &+ UInt64(sink.points.last?.bitPattern ?? 0)
}

func bench(_ entry: Entry) {
    let path = entry.path
    let embedded = Array(("q1 2 3 4X" + path + "425L7 8").utf8)
    let range = 9..<(embedded.count - 7)
    func timed(_ name: String, _ task: () -> UInt64) {
        var sum: UInt64 = 0
        for _ in 0..<max(2, entry.iterations / 20) {
            sum &+= task()
        }
        let clock = ContinuousClock()
        let begin = clock.now
        for _ in 0..<entry.iterations {
            sum &+= task()
        }
        let time = (clock.now - begin).components
        let nanos = Double(time.seconds) * 1e9 + Double(time.attoseconds) / 1e9
        print(name + "-" + entry.name, nanos / Double(entry.iterations), sum)
    }
    timed("core") {
        let target = Trace()
        precondition(LoomPathData.parse(path, into: target))
        return consume(target)
    }
    timed("compiler") {
        var target = PathSink(points: [], verbs: [], joins: nil)
        precondition(target.parse(bytes: embedded, range: range, maxPoints: 400000))
        return consume(target)
    }
    if entry.name == "arcs" {
        timed("joins") {
            var target = PathSink(points: [], verbs: [], joins: [])
            precondition(target.parse(bytes: embedded, range: range, maxPoints: 400000))
            return consume(target)
        }
    }
}

let data = try Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))
if CommandLine.arguments[1].hasSuffix("cases.json") {
    run(try JSONDecoder().decode([String].self, from: data))
} else {
    for entry in try JSONDecoder().decode([Entry].self, from: data) {
        bench(entry)
    }
}
