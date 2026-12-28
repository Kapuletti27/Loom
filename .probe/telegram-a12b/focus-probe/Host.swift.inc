    #if os(Linux)
    private weak var host3433: Screen?
    private var phase3433 = 0
    private var aligned3433 = false
    private var route3433 = ""
    private var proof3433: [String: Any] = [:]

    private func advance3433(_ page: Shown) {
        func fail(_ reason: String) {
            start.warn("focus-3433-error " + reason)
            reportAndClose(page, [:])
        }
        func advance() {
            phase3433 += 1
            var next = page
            next.steps = 0
            next.calm = 0
            shown = next
        }
        guard page.calm >= Self.calmSteps || page.steps >= Self.mostSteps else { return }
        let candidates = Self.documents(in: page.screen).filter {
            $0.window != nil && $0.runtime.value(of: "probe3433") != nil
        }
        guard candidates.count == 1, let view = candidates.first, let screen = view.surface as? Screen,
              screen.runtime === view.runtime, screen.runtime.exceeded == nil,
              let route = screen.runtime.value(of: "probe3433")?.asString, ["forward", "back"].contains(route),
              screen.runtime.lazyForEaches.count == 1, let list = screen.runtime.lazyForEaches.first,
              list.lazyRows?.count == 200, let scroll = LoomFocusTraversal.firstScroll(in: screen.runtime.root),
              scroll.style.id == "virtual3433", scroll.maxScrollOffset > 5000,
              scroll.contentInsetTop == 46, scroll.contentInsetBottom == 0 else { return fail("document") }
        let back = route == "back", origin = back ? "after" : "before", edge = back ? 199 : 0
        func rows() -> [Int] {
            guard let current = list.lazyRows else { return [] }
            return current.indices.filter { current[$0] != nil }
        }
        if phase3433 == 0 {
            host3433 = screen
            route3433 = route
            let buttons = LoomFocusTraversal.order(in: screen.runtime, keeping: nil) { $0.kind == .button }
            guard let anchor = buttons.first(where: { $0.style.id == origin }),
                  view.scroll(id: "virtual3433", toOffset: back ? 0 : scroll.maxScrollOffset, animated: false)
                else { return fail("anchor") }
            screen.focusControl(anchor)
            return advance()
        }
        guard host3433 === screen, route3433 == route, let active = screen.focused,
              active.kind == .button, view.automationVisible(active), screen.ring3433 > 0,
              let ack = ProcessInfo.processInfo.environment["TELEGRAM_3433_ACK"] else { return fail("focus") }
        if phase3433 == 1 || phase3433 == 2 {
            guard active.style.id == origin, list.lazyRows?[edge] == nil, list.lazyRows?[100] == nil
                else { return fail("origin") }
            let wanted = back ? 0 : scroll.maxScrollOffset
            if phase3433 == 1 && abs(scroll.scrollOffset.y - wanted) >= 0.5 && !aligned3433 {
                aligned3433 = true
                guard view.scroll(id: "virtual3433", toOffset: wanted, animated: false) else { return fail("align") }
                var next = page
                next.calm = 0
                next.steps = 0
                shown = next
                return
            }
            let initial = rows()
            let before = screen.geometry3433(active, scroll)
            guard before.count == 13, before.allSatisfy({ $0.isFinite }) else { return fail("geometry") }
            let viewportFrame = Array(before[4..<8])
            if phase3433 == 1 {
                proof3433 = ["route": route, "origin": origin, "initial": initial,
                             "max": Double(scroll.maxScrollOffset), "y0": Double(scroll.scrollOffset.y),
                             "viewport": Double(scroll.frame.height), "content": Double(scroll.contentSize.height),
                             "viewportFrame": viewportFrame,
                             "insetTop": Double(scroll.contentInsetTop), "insetBottom": Double(scroll.contentInsetBottom),
                             "count": list.rowCount, "estimate": Double(list.rowHeightEstimate), "aligned": aligned3433]
                report("focus-3433-before", proof3433)
                return advance()
            }
            guard FileManager.default.fileExists(atPath: ack + ".before") else {
                if page.steps >= Self.mostSteps { fail("before-ack") }
                return
            }
            guard viewportFrame == (proof3433["viewportFrame"] as? [Double]),
                  Double(scroll.contentSize.height) == (proof3433["content"] as? Double),
                  Double(scroll.frame.height) == (proof3433["viewport"] as? Double),
                  Double(list.rowHeightEstimate) == (proof3433["estimate"] as? Double),
                  initial == (proof3433["initial"] as? [Int]), Double(scroll.scrollOffset.y) == (proof3433["y0"] as? Double)
                else { return fail("presentation changed") }
            let flags: UInt32 = back ? 1 : 0
            let old = screen.counts3433
            if !screen.takes("tab", modifiers: flags) { screen.key("tab", modifiers: flags) }
            guard let chosen = screen.focused, chosen.parent?.parent === list, chosen.kind == .button,
                  let index = list.lazyRows?.firstIndex(where: { $0 === chosen.parent }),
                  chosen.style.id == "r\(index)" else { return fail("dispatch") }
            proof3433["index"] = index
            proof3433["immediate"] = rows()
            proof3433["calls"] = old.indices.map { screen.counts3433[$0] - old[$0] }
            return advance()
        }
        guard let index = proof3433["index"] as? Int, active.style.id == "r\(index)",
              list.lazyRows?[index]?.children.first === active else { return fail("target") }
        let geometry = screen.geometry3433(active, scroll)
        guard geometry.count == 13, geometry.allSatisfy({ $0.isFinite }) else { return fail("geometry") }
        if phase3433 == 3 {
            proof3433["geometry"] = geometry
            proof3433["final"] = rows()
            proof3433["ringHeight"] = screen.ring3433
            proof3433["y1"] = Double(scroll.scrollOffset.y)
            proof3433["lastMax"] = Double(scroll.maxScrollOffset)
            proof3433["lastContent"] = Double(scroll.contentSize.height)
            proof3433["lastViewport"] = Double(scroll.frame.height)
            report("focus-3433-after", proof3433)
            return advance()
        }
        guard FileManager.default.fileExists(atPath: ack + ".after") else {
            if page.steps >= Self.mostSteps { fail("after-ack") }
            return
        }
        guard geometry == (proof3433["geometry"] as? [Double]),
              screen.ring3433 == (proof3433["ringHeight"] as? Double),
              Double(scroll.contentSize.height) == (proof3433["lastContent"] as? Double),
              Double(scroll.frame.height) == (proof3433["lastViewport"] as? Double),
              rows() == (proof3433["final"] as? [Int]), Double(scroll.scrollOffset.y) == (proof3433["y1"] as? Double)
            else { return fail("target changed") }
        report("focus-3433-result", proof3433)
        phase3433 = 0
        proof3433 = [:]
        reportAndClose(page, [:])
    }
    #endif
