    #if os(Linux)
    private func advanceSegment3437(_ page: Shown) {
        if let (partial, pressFresh) = segment3437Control {
            if !segment3437AskedForFrame {
                segment3437AskedForFrame = true
                report("segment-3437-capture", ["after_stale": partial["after_stale"] as? String ?? ""])
                return resetSegment3437Clock(page)
            }
            let marker = ProcessInfo.processInfo.environment["TELEGRAM_3437_CAPTURE_ACK"]
            guard let marker, FileManager.default.fileExists(atPath: marker) else {
                if page.steps >= Self.mostSteps {
                    start.warn("segment-3437-error screenshot was not acknowledged")
                    return reportAndClose(page, [:])
                }
                return
            }
            segment3437Control = nil
            if let control = pressFresh() {
                var result = partial
                result["after_fresh"] = control
                report("segment-3437-result", result)
            } else {
                start.warn("segment-3437-error fresh action did not resolve")
            }
            return reportAndClose(page, [:])
        }
        if let check = segment3437Pending {
            segment3437Pending = nil
            guard let result = check() else {
                start.warn("segment-3437-error comparison did not resolve")
                return reportAndClose(page, [:])
            }
            segment3437Control = result
            segment3437AskedForFrame = false
            return resetSegment3437Clock(page)
        }
        let candidates = Self.documents(in: page.screen).flatMap { view -> [(LoomView, Screen, Element)] in
            guard view.window != nil, let screen = view.surface as? Screen,
                  let element = screen.sampleSegment3437(), view.automationVisible(element) else { return [] }
            return [(view, screen, element)]
        }
        guard candidates.count == 1, let (view, screen, element) = candidates.first,
              let check = screen.prepareSegment3437(element) else {
            start.warn("segment-3437-error initial strip missing or ambiguous")
            return reportAndClose(page, [:])
        }
        segment3437Pending = { [weak view, weak screen] in
            guard let view, let screen, view.window != nil, (view.surface as? Screen) === screen else { return nil }
            return check()
        }
        resetSegment3437Clock(page)
    }

    private func resetSegment3437Clock(_ page: Shown) {
        var pending = page
        pending.calm = 0
        pending.steps = 0
        shown = pending
    }
    #endif

