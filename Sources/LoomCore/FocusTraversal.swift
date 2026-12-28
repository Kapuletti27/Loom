import Foundation
import LoomGeometry

public enum LoomFocusTraversal {
    public static let revealMargin: CGFloat = 8

    public static func order(in runtime: LoomRuntime, keeping kept: Element?, isInteractive: (Element) -> Bool) -> [Element] {
        walk(in: runtime, keeping: kept, forward: nil, isInteractive: isInteractive) { element, _ in element }
    }

    private static func walk<Stop>(in runtime: LoomRuntime, keeping kept: Element?, forward: Bool?,
                                   isInteractive: (Element) -> Bool, project: (Element, Int?) -> Stop) -> [Stop] {
        var stops: [Stop] = []
        func visit(_ e: Element, silent: Bool) {
            if e.style.hidden || e.style.skipsTab { return }
            let silent = silent || e.style.accessibilityRole == "none"
            if e === kept || !e.style.disabled && (LoomInputLookup.isInput(e) || !silent && isInteractive(e)) {
                stops.append(project(e, nil))
                if !e.style.disabled, e.kind == .button { return }
            }
            if e.kind == .fits || e.isPager {
                if let chosen = selectedChild(of: e) { visit(chosen, silent: silent) }
            } else if e.lazyRows != nil {
                let rows = e.children.sorted { rowIndex($0) < rowIndex($1) }
                var start = 0
                for index in 0...rows.count {
                    let end = index == rows.count ? e.rowCount : rowIndex(rows[index])
                    if let forward, !silent, start < end { stops.append(project(e, forward ? start : end - 1)) }
                    if index < rows.count { visit(rows[index], silent: silent) }
                    start = end + 1
                }
            } else {
                for child in e.children { visit(child, silent: silent) }
            }
        }
        visit(runtime.root, silent: false)
        return stops
    }

    package static func step(in runtime: LoomRuntime, after current: Element?, forward: Bool, fieldsOnly: Bool = false,
                             handOver: () -> Bool = { false }, isInteractive: (Element) -> Bool = \.isInteractive)
                             -> (element: Element, built: Bool)? {
        let stops = walk(in: runtime, keeping: current, forward: fieldsOnly ? nil : forward,
                         isInteractive: { !fieldsOnly && isInteractive($0) }) { (element: $0, row: $1) }
        let start = stops.firstIndex { $0.row == nil && $0.element === current } ?? (forward ? -1 : stops.count)
        for distance in stops.indices {
            let index = forward ? start + distance + 1 : start - distance - 1
            if !fieldsOnly, index == (forward ? stops.count : -1), handOver() { return nil }
            let (item, row) = stops[(index + stops.count) % stops.count]
            guard let row else { return (item, false) }
            guard runtime.canRealizeButtonRow(in: item), let realized = runtime.realize(item, row: row) else { continue }
            if runtime.exceeded == nil, let target = realized.children.first, isInteractive(target) { return (target, true) }
            runtime.unrealize(item, row: row)
        }
        return nil
    }

    public static func fields(after control: Element?, in runtime: LoomRuntime) -> ArraySlice<Element> {
        guard let control, !LoomInputLookup.isInput(control) else { return [] }
        return order(in: runtime, keeping: control) { _ in false }.drop { $0 !== control }.dropFirst()
    }

    private static func rowIndex(_ row: Element) -> Int { row.locals.last?.asInt ?? 0 }

    private static func selectedChild(of element: Element) -> Element? {
        if element.kind == .fits { return element.chosenAlternative }
        let pages = element.layoutChildren
        return pages.isEmpty ? nil : pages[element.selectedPage]
    }

    private static func includes(_ child: Element, in parent: Element) -> Bool {
        (parent.kind != .fits && !parent.isPager) || selectedChild(of: parent) === child
    }

    package static func isSelected(_ element: Element) -> Bool {
        var child = element
        while let parent = child.layoutParent {
            if !includes(child, in: parent) { return false }
            child = parent
        }
        return true
    }

    public static func isVisible(_ element: Element, in runtime: LoomRuntime, forTab: Bool) -> Bool {
        for child in sequence(first: element, next: \.parent) {
            if child.style.hidden || forTab && child.style.skipsTab { return false }
            if child === runtime.root { return true }
            if !child.kind.isTransparent, let container = child.layoutParent, !includes(child, in: container) { return false }
        }
        return false
    }

    static func speaksChild(_ child: Element, in parent: Element) -> Bool {
        let owner = parent.kind.isTransparent ? parent.layoutParent : parent
        guard let owner, owner.isPager else { return parent.hostsChosenAlternative(child) }
        guard let page = selectedChild(of: owner) else { return false }
        return child === page || child.kind.isTransparent && page.isDescendant(of: child)
    }

    public static func speaks(_ focused: Element?, inside row: Element, readsSensitive: @autoclosure () -> Bool) -> Bool {
        guard let focused, focused !== row else { return false }
        return focused.nearest {
            $0 === row || $0.style.hidden || LoomAccessibilityRole.isWithheld($0.style.accessibilityRole, readsSensitive: readsSensitive())
        } === row
    }

    public static func isWithheld(_ e: Element, readsSensitive: Bool) -> Bool {
        sequence(first: e, next: \.parent).contains { $0.style.hidden || LoomAccessibilityRole.isWithheld($0.style.accessibilityRole, readsSensitive: readsSensitive) }
    }

    public static func fieldId(_ e: Element) -> String? {
        e.nearest { !$0.style.id.isEmpty }?.style.id
    }

    public static func next(in items: [Element], after focused: Element?, forward: Bool) -> Element? {
        guard !items.isEmpty else { return nil }
        guard let index = items.firstIndex(where: { $0 === focused }) else { return forward ? items.first : items.last }
        return items[(index + (forward ? 1 : -1) + items.count) % items.count]
    }

    public static func firstScroll(in root: Element, isVisible: (Element) -> Bool = { !$0.style.hidden },
                                   matches: (Element) -> Bool = { $0.kind == .scroll && $0.maxScrollOffset > 0 }) -> Element? {
        firstTarget(in: root, isVisible: isVisible) { matches($0) ? $0 : nil }
    }

    static func firstTarget<T>(in root: Element, isVisible: (Element) -> Bool, open: (Element) -> T?) -> T? {
        guard isVisible(root) else { return nil }
        if let target = open(root) { return target }
        if root.kind == .fits || root.isPager { return selectedChild(of: root).flatMap { firstTarget(in: $0, isVisible: isVisible, open: open) } }
        for child in root.children {
            if let found = firstTarget(in: child, isVisible: isVisible, open: open) { return found }
        }
        return nil
    }

    public static func absoluteFrame(_ e: Element) -> CGRect { e.layoutFrameInRoot }

    private static func focusFrame(_ e: Element) -> CGRect { e.frameInRoot(from: e.frame) }

    package static func reveal(_ e: Element, scroll: (Element, CGFloat) -> Void) {
        for ancestor in sequence(first: e, next: \.layoutParent).dropFirst() where ancestor.kind.isScroll {
            let frame = focusFrame(e)
            let viewport = focusFrame(ancestor)
            let horizontal = ancestor.kind == .hscroll
            let before = horizontal ? frame.minX - viewport.minX : frame.minY - (viewport.minY + ancestor.contentInsetTop)
            let after = horizontal ? frame.maxX - viewport.maxX : frame.maxY - (viewport.maxY - ancestor.contentInsetBottom)
            if before < 0 { scroll(ancestor, before - revealMargin) }
            else if after > 0 { scroll(ancestor, after + revealMargin) }
        }
    }

    public static func ring(around e: Element, in runtime: LoomRuntime, drawn: ((Element) -> CGRect)? = nil) -> (frame: CGRect, radius: CGFloat)? {
        let place = drawn ?? focusFrame
        let frame = place(e)
        var ring = frame.insetBy(dx: -3, dy: -3)
        let radius = max(4, min(e.style.cornerRadius + 3, ring.height / 2))
        var top = e
        while !top.style.hidden, let ancestor = top.parent {
            if ancestor.kind.isScroll {
                let viewport = place(ancestor)
                guard viewport.intersects(frame) else { return nil }
                ring = ring.intersection(viewport.insetBy(dx: -3, dy: -3))
            }
            top = ancestor
        }
        return top === runtime.root && !top.style.hidden ? (ring, radius) : nil
    }
}
