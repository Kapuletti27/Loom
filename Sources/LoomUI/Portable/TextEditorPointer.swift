import Foundation
import LoomCore
import LoomGeometry

enum LoomDragScroll {
    static var timer: Timer? { didSet { oldValue?.invalidate() } }
    private static let release = LoomView.input.monitor([.primaryDown, .primaryUp, .moved]) { _ in
        timer = nil
        return false
    }

    static func keep(_ step: @escaping () -> Void) {
        _ = release
        let next = Timer(fire: Date(timeIntervalSinceNow: LoomAutoscroll.interval), interval: 0, repeats: false) { _ in step() }
        RunLoop.main.add(next, forMode: .common)
        timer = next
    }
}

extension LoomTextEditor {
    func press(_ event: LoomInputEvent, at point: CGPoint) -> Bool {
        guard viewport != nil else { return false }
        switch event.eventKind {
        case .primaryDown:
            takeFocus()
            if composition != nil, inputMethodTakes(event) { return true }
            unmark()
            dragGranularity = event.clickCount >= 3 ? .paragraph : event.clickCount == 2 ? .word : .character
            let target = dragTarget(at: point)
            let extending = event.eventModifiers.contains(.shift)
            if dragGranularity != .character {
                dragOrigin = target
                setSelection(target, user: true)
            } else if !extending, pointInSelection(point) {
                pendingDrag = (event, selection, target.location)
                dragOrigin = nil
            } else {
                dragOrigin = extending ? NSRange(location: anchor, length: 0) : target
                if !extending { pendingUpstream = hitIsUpstream(point, target.location) }
                move(target.location, extending: extending)
            }
        case .primaryDragged:
            if let pending = pendingDrag {
                let start = location(of: pending.event)
                if hypot(point.x - start.x, point.y - start.y) >= LoomTextDrop.threshold {
                    pendingDrag = nil
                    beginTextDrag(range: pending.range, event: pending.event)
                }
                return true
            }
            guard let origin = dragOrigin else { return true }
            let outside = !isVisible(point)
            scrollEnclosingView(toward: event)
            autoscrollWithinBounds(toward: point)
            LoomDragScroll.timer = nil
            if outside { LoomDragScroll.keep { [weak self] in self.map { _ = $0.press(event, at: $0.location(of: event)) } } }
            let target = dragTarget(at: point)
            let start = min(origin.location, target.location)
            let end = max(NSMaxRange(origin), NSMaxRange(target))
            (anchor, head) = target.location < origin.location ? (end, start) : (start, end)
            finishSelection(from: origin, user: true)
        case .primaryUp:
            if composition != nil { _ = inputMethodTakes(event) }
            if let pending = pendingDrag {
                pendingDrag = nil
                pendingUpstream = hitIsUpstream(location(of: pending.event), pending.index)
                move(pending.index, extending: false)
            }
            LoomDragScroll.timer = nil
            dragOrigin = nil
        default:
            return false
        }
        return true
    }

    private func dragTarget(at point: CGPoint) -> NSRange {
        switch dragGranularity {
        case .character: NSRange(location: index(at: point), length: 0)
        case .word: wordRange(at: characterIndex(at: point))
        case .paragraph: paragraphRange(at: index(at: point))
        }
    }

    func setFocused(_ value: Bool) {
        let changed = focused != value
        focused = value
        if changed { onFocusChange?(value) }
        restartBlink()
        refreshSelection()
    }
}
