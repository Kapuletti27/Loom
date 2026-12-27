// Isolated controller test. Use the real subscription, receive, send, cancellation,
// select and reducer code. Replace the Postbox signal and device with controlled inputs.
public struct Message { let id: Int; var file: File? }
public struct MessageIndex { let number: Int; init(_ m: Message) { number = m.id } }
struct File { let fileId: Int }
typealias MediaId = Int
func audioMessageFile(_ t: Message) -> File? { t.file }
struct Resource { let id: String }
struct APSongItemEntry {
    let message: Message
    var file: File? { message.file }
    func isEqual(to id: Int) -> Bool { message.id == id }
}
typealias APEntry = APSongItemEntry
final class APSongItem {
    let entry: APEntry
    init(_ id: Int, _ file: Int? = nil) { self.entry = APEntry(message: Message(id: id, file: File(fileId: file ?? id))) }
    var stableId: APEntryId { .id(entry.message.id) }
    var resource: Resource { Resource(id: String(mediaFile!.fileId)) }
    var mediaFile: File? { entry.file }
    func updateMetadata(from other: APSongItem) {}
}
protocol Disposer { func dispose() }
final class MetaDisposable: Disposer {
    var item: Disposer?
    var disposed = false
    func set(_ x: Disposer?) {
        if disposed { x?.dispose(); return }
        let before = item
        item = x
        before?.dispose()
    }
    func dispose() { disposed = true; item?.dispose(); item = nil }
}
struct Ready {
    enum Value { case single(Bool) }
    func set(_ v: Value) {}
}
final class Feed: Disposer {
    let anchor: Int?
    var disposed = false
    var send: ((Snap) -> Void)?
    init(_ anchor: Int?) { self.anchor = anchor }
    func start(next: @escaping (Snap) -> Void) -> Disposer { send = next; return self }
    func emit(_ ids: [Int], _ preferred: Int?, file: Int? = nil) {
        send!(Snap(items: ids.enumerated().map { APSongItem($0.element, $0.offset == preferred ? file : nil) }, preferred: preferred))
    }
    func dispose() { disposed = true }
}
struct Snap {
    let items: [APSongItem], preferred: Int?
    let profile: Int? = nil, updated = false
}
final class Owner {
    var feeds = [Feed]()
    weak var current: Controller?
}
enum APPlaylistSource {
    case chat(Int, isScheduled: Bool, MessageIndex?, [Message], voice: Bool)
    func snapshots(account: Owner, filter: Int?, original: MessageIndex?) -> Feed {
        let f = Feed(original?.number)
        account.feeds.append(f)
        return f
    }
}
final class Controller {
    let account = Owner()
    var context: Owner { account }
    static func current(_ context: Owner) -> Controller? { context.current }
    let playlist = MetaDisposable(), ready = Ready()
    var messageFilter: Int?, currentState: Int?
    var model = APPlayback(kind: .music, rate: 1, volume: 1)
    var state: APPlaybackState { model.state }
    var items = [APSongItem]()
    var song: APSongItem?
    var source = APPlaylistSource.chat(17, isScheduled: false, nil, [], voice: false)
    var grants = true
    var track: Int? { song?.entry.message.id }
    var feeds: [Feed] { account.feeds }
    init() {
        account.current = self
        send(.start)
        feeds[0].emit([321,320,319],1)
        precondition(track == 320 && state.status == .playing)
    }
    func press(_ id: Int, anchor: Int? = nil) {
        let message = Message(id: id, file: File(fileId: id))
        playFromPlaylist(message, original: MessageIndex(Message(id: anchor ?? id, file: nil)))
    }
    func run(_ event: APPlayback.Event, _ from: UUID? = nil) { send(event, from: from) }
    func playOrPause() -> Bool { send(state.status == .playing ? .pause : .play) }
// DECLARATION
// SELECT
// SUBSCRIBE
        switch effect {
        case .subscribe: subscribe(source)
        case .unsubscribe: playlist.set(nil)
        case .bind: song = items[model.current!]
        case .authorize(let key): if grants { forward(.authorized(key, true, nil)) }
        case .advance(let i): send(.select(i))
        case .finish: send(.complete)
        default: break
        }
    }
}
func checkPending() {
    do {
        let p = Controller(), old = p.model.session
        p.press(41, anchor: 40)
        precondition(p.feeds[1].anchor == 40 && !p.feeds[0].disposed)
        p.run(.ended,old)
        precondition(p.track == 320)
        p.feeds[1].emit([42,41,40],1)
        precondition(p.track == 41 && p.feeds[0].disposed && !p.feeds[1].disposed)
        p.run(.ended,old)
        precondition(p.track == 41)
        p.run(.step(forward:true))
        p.feeds[1].emit([43,42,41,40],2)
        precondition(p.track == 42)
        print("PASS explicit tap beats natural end, original anchor, normal refresh")
    }
    for removed in [true,false] {
        let p = Controller()
        p.press(41)
        p.run(.ended,p.model.session)
        if removed { p.feeds[1].emit([42,40],nil) } else { p.feeds[1].emit([42,41],1,file:4041) }
        precondition(p.feeds[1].disposed && !p.feeds[0].disposed && p.track == 321)
        print("PASS old queue advances once after",removed ? "missing message" : "edited file")
    }
    do {
        let p = Controller()
        p.press(41)
        p.run(.ended,p.model.session)
        p.press(17)
        precondition(p.feeds[1].disposed)
        p.feeds[1].emit([41],0)
        precondition(p.track == 320)
        p.feeds[2].emit([18,17],1)
        precondition(p.track == 17)
        print("PASS latest row wins and stale delivery ignored")
    }
    do {
        let p = Controller()
        p.run(.pause)
        p.press(41)
        p.grants = false
        p.run(.play)
        precondition(p.state.status == .paused && p.feeds[1].disposed)
        p.feeds[1].emit([41],0)
        precondition(p.track == 320)
        print("PASS pending selection abandoned while resume awaits permission")
    }
    for event in [APPlayback.Event.pause, .seek(0.4), .stop, .cleanup, .step(forward:true)] {
        let p = Controller()
        if case .seek = event { p.run(.status(MediaPlayerStatus()),p.model.session) }
        p.press(41)
        p.run(event)
        let held = p.track
        precondition(p.feeds[1].disposed)
        p.feeds[1].emit([41],0)
        precondition(p.track == held)
        print("PASS cancels pending on",event)
    }
    do {
        let p = Controller()
        p.press(41)
        p.account.current = nil
        p.feeds[1].emit([41],0)
        precondition(p.track == 320 && p.feeds[1].disposed)
        print("PASS old page cannot replace a different player")
    }
}
checkPending()
