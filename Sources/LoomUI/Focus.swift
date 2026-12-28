import Foundation
import LoomCore

extension LoomView {
    var isPassivePreview: Bool {
        sequence(first: self as LoomPlatformView, next: \.superview).dropFirst().contains {
            ($0 as? LoomNativeContainerView)?.surface?.passive == true
        }
    }

    func focusables(keeping kept: Element? = nil) -> [Element] {
        LoomFocusTraversal.order(in: runtime, keeping: kept, isInteractive: isInteractive)
    }

    func clearFocusOutsideSelection() {
        if let focused, !LoomFocusTraversal.isVisible(focused, in: runtime, forTab: false) { focus(nil) }
    }

    public func absoluteFrame(_ e: Element) -> CGRect {
        LoomFocusTraversal.absoluteFrame(e)
    }

    public func moveFocus(forward: Bool) {
        guard !isPassivePreview,
              let next = LoomFocusTraversal.step(in: runtime, after: focused, forward: forward, isInteractive: isInteractive) else { return }
        if next.built {
            let previous = focused, responder = window?.firstResponder
            update(force: true)
            guard focused === previous, window?.firstResponder === responder,
                  !next.element.style.disabled, LoomFocusTraversal.isVisible(next.element, in: runtime, forTab: true) else { return }
        }
        focus(next.element)
    }

    public func focus(_ e: Element?) {
        guard FocusPlan.request(e, isPassive: isPassivePreview) != .ignore else { return }
        let previous = focused
        let announces = previous !== e && window?.firstResponder === self
        focused = e
        let keepsRing = e.flatMap(takeFirstResponder(for:))
        guard focused === e else { return }
        if let e, keepsRing == true {
            scrollIntoView(e)
            drawFocusRing(around: e)
            if announces, window?.firstResponder === self, readsSensitive || !accessibilityElements.isEmpty,
               let ax = accessibilityFocusedUIElement as? LoomAccessibilityElement { focusAnnouncer(ax) }
        } else if e != nil, keepsRing == nil {
            guard let previous, LoomFocusTraversal.isVisible(previous, in: runtime, forTab: false) else { return focus(nil) }
            focused = previous
            return placeFocusRing()
        } else {
            focusRing.isHidden = true
            if e != nil { focusRing.removeFromSuperlayer() }
        }
        publishFocusedField()
    }

    func holdsFirstResponder(for e: Element) -> Bool {
        FocusPlan.holdsResponder(e, input: focusedInputElement, viewResponds: window?.firstResponder === self)
    }

    func takeFirstResponder(for e: Element) -> Bool? {
        let target = FocusPlan.responder(for: e, control: { keyFieldResponder($0) ?? materializedInput($0)?.responder }, field: textField(for:))
        let accepted = switch target {
        case let .control(responder): window?.makeFirstResponder(responder)
        case let .field(field): window?.makeFirstResponder(field)
        case .view: window?.makeFirstResponder(self)
        }
        return accepted == false ? nil : target.keepsRing
    }

    func drawFocusRing(around e: Element) {
        LoomLayerTransaction.begin(animated: false)
        focusRing.borderColor = theme.color(nil, default: "accent").copy(alpha: 0.6)
        if focusRing.superlayer == nil { content.addSublayer(focusRing) }
        focusRing.zPosition = 1000
        placeFocusRing()
        LoomLayerTransaction.commit()
    }

    func placeFocusRing() {
        guard focusRing.superlayer != nil, let e = focused else { return }
        let ring = LoomFocusTraversal.ring(around: e, in: runtime)
        LoomLayerTransaction.begin(animated: false)
        if let ring {
            focusRing.frame = ring.frame
            focusRing.cornerRadius = ring.radius
        }
        focusRing.isHidden = ring == nil
        LoomLayerTransaction.commit()
    }
}
