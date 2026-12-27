// The queue reducer is compiled from the client checkout. These inert types
// stand in for the media engine. No device, codec or app is exercised here.
import Foundation
typealias MediaResourceId = String
enum APEntryId: Hashable { case id(Int) }
enum APState { case waiting, fetching(Float) }
struct MediaPlayerStatus: Equatable {
    enum Status { case playing }
    var duration = 10.0, timestamp = 1.0, baseRate = 1.0, generationTimestamp = 1.0
    var status: Status = .playing
    var isFailed = false
    var audioState: APState { .waiting }
    func withUpdatedDuration(_ value: Double) -> Self { var v = self; v.duration = value; return v }
    func withUpdatedTimestamp(_ value: Double) -> Self { var v = self; v.timestamp = value; return v }
}
func apItemStatusAfterSeek(_ status: MediaPlayerStatus, progress: Double) -> MediaPlayerStatus {
    status.withUpdatedTimestamp(progress * status.duration)
}
func tracks(_ ids: [Int]) -> [APPlayback.Track] {
    ids.map { APPlayback.Track(id: .id($0), resource: String($0)) }
}
func testWindow(_ order: APPlaybackState.OrderState, expected: Int) {
    let anchor = UUID()
    var model = APPlayback(kind: .music, rate: 1.25, volume: 0.5)
    _ = model.reduce(.start, from: nil, request: anchor, choice: 0)
    _ = model.reduce(.order(order), from: nil, request: UUID(), choice: 0)
    let old = UUID()
    _ = model.reduce(.playlist(tracks(Array((222...321).reversed())), preferred: 0, updated: false), from: anchor, request: old, choice: 0)
    _ = model.reduce(.authorized(old, true, nil), from: old, request: UUID(), choice: 0)
    precondition(model.current == 0 && model.state.status == .playing)
    let ids = Array((1...141).reversed())
    let pick = UUID()
    let snapshot = APPlayback.Event.playlist(tracks(ids), preferred: 100, updated: false, selecting: true)
    precondition(model.reduce(snapshot, from: UUID(), request: pick, choice: 0) == nil)
    precondition(model.current == 0 && model.session == old)
    let effects = model.reduce(snapshot, from: anchor, request: pick, choice: 0)!
    for effect in effects { if case .ready = effect { fatalError("duplicate ready") } }
    precondition(ids[model.current!] == 41 && model.session == pick && model.subscription == anchor)
    precondition(model.state.volume == 0.5 && model.state.baseRate == 1.25 && model.state.orderState == order)
    precondition(model.reduce(.ended, from: old, request: UUID(), choice: 0) == nil)
    _ = model.reduce(.authorized(pick, true, nil), from: pick, request: UUID(), choice: 0)
    let next = model.reduce(.ended, from: pick, request: UUID(), choice: 0)!
    var advanced = [Int]()
    for effect in next {
        if case let .advance(index) = effect {
            advanced.append(ids[index])
            _ = model.reduce(.select(index), from: nil, request: UUID(), choice: 0)
        }
    }
    precondition(advanced == [expected])
    _ = model.reduce(.playlist(tracks(ids), preferred: 100, updated: true), from: anchor, request: UUID(), choice: 0)
    precondition(ids[model.current!] == expected)
    _ = model.reduce(.cleanup, from: nil, request: UUID(), choice: 0)
    precondition(model.reduce(snapshot, from: anchor, request: UUID(), choice: 0) == nil)
    print("PASS", order, "321 -> 41 ->", expected, "and stale event rejection")
}
func testShuffle() {
    let anchor = UUID()
    var model = APPlayback(kind: .music, rate: 1, volume: 1)
    _ = model.reduce(.start, from: nil, request: anchor, choice: 0)
    _ = model.reduce(.order(.random), from: nil, request: UUID(), choice: 0)
    _ = model.reduce(.playlist(tracks([4,3,2]), preferred: 1, updated: false), from: anchor, request: UUID(), choice: 0)
    _ = model.reduce(.step(forward: true), from: nil, request: UUID(), choice: 0)
    precondition(model.current == 0)
    _ = model.reduce(.playlist(tracks([3,2,1]), preferred: 2, updated: false, selecting: true), from: anchor, request: UUID(), choice: 0)
    precondition(model.current == 2)
    _ = model.reduce(.step(forward: true), from: nil, request: UUID(), choice: 0)
    precondition(model.current == 1, "track 3 was already played")
    print("PASS overlapping shuffle history")
}
testWindow(.normal, expected: 42)
testWindow(.reversed, expected: 40)
testShuffle()

func testRepeatAndStop() {
    let anchor = UUID()
    var model = APPlayback(kind: .music, rate: 1, volume: 0)
    _ = model.reduce(.start, from: nil, request: anchor, choice: 0)
    _ = model.reduce(.playlist(tracks([320,319]), preferred: 0, updated: false), from: anchor, request: UUID(), choice: 0)
    _ = model.reduce(.cycleRepeat(oneFirst: true), from: nil, request: UUID(), choice: 0)
    let pick = UUID()
    _ = model.reduce(.playlist(tracks([42,41,40]), preferred: 1, updated: false, selecting: true), from: anchor, request: pick, choice: 0)
    precondition(model.current == 1 && model.state.repeatState == .one)
    let effects = model.reduce(.ended, from: pick, request: UUID(), choice: 0)!
    precondition(effects.contains { if case .advance(1) = $0 { return true }; return false })
    _ = model.reduce(.stop, from: nil, request: UUID(), choice: 0)
    precondition(model.reduce(.ended, from: pick, request: UUID(), choice: 0) == nil)
    print("PASS repeat-one and stale completion after stop")
}
testRepeatAndStop()
