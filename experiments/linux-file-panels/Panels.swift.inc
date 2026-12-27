    private var checkIndex = 0
    private var waitingForDialog = false
    private var framesAfterCompletion = 0
    private var results: [String] = []
    private func panelEvent(_ value: String) {
        FileHandle.standardError.write(Data(("panel3882 " + value + "\n").utf8))
    }

    private func checkPanels(_ context: StartContext) {
        let env = ProcessInfo.processInfo.environment
        guard env["TG_PANEL_BUILD"] == "__REVISION__", TelegramStart.press == nil,
              context.account.peerId == PeerId(namespace: Namespaces.Peer.CloudUser, id: ._internalFromInt64Value(7_770_001)),
              let path = env["TG_PANEL_FIXTURE"] else { exit(70) }
        if checkIndex == 0 {
            checkIndex = 1
            panelEvent("ready \(type(of: Platform.current.filePanels))")
            return
        }
        guard FileManager.default.fileExists(atPath: path + "/go"), !waitingForDialog else { return }
        framesAfterCompletion += 1
        guard framesAfterCompletion >= 20 else { return }
        framesAfterCompletion = 0
        let step = checkIndex
        checkIndex += 1
        waitingForDialog = true
        func finish(_ result: String) {
            guard Thread.isMainThread, results.count == step - 1, waitingForDialog else { exit(71) }
            results.append(result)
            panelEvent("result \(step) " + result)
            waitingForDialog = false
        }
        let host = PlatformPanelHost.sheet(window: start.window)
        let directory = URL(fileURLWithPath: path, isDirectory: true)
        switch step {
        case 1:
            panelEvent("show open")
            FeatureFilePanelsHooks.filePanel(with: ["txt"], allowMultiple: true, for: start.window) { paths in
                finish(paths == [path + "/letters.txt"] ? "chosen" : paths == nil ? "none" : "wrong")
            }
        case 2:
            panelEvent("show folder")
            let request = PlatformOpenPanelRequest(canChooseFiles: false, canChooseDirectories: true, directoryURL: directory)
            Platform.current.filePanels.open(request, host: host) { result in
                switch result {
                case let .chosen(urls): finish(urls.map(\.path) == [path + "/Folder"] ? "chosen" : "wrong")
                case .cancelled: finish("cancelled")
                case .failed: finish("failed")
                }
            }
        case 3:
            panelEvent("show save")
            let request = PlatformSavePanelRequest(nameFieldStringValue: "out.txt", directoryURL: directory)
            FeatureFilePanelsHooks.askWhereToSave(request, host: host) { result in
                switch result {
                case let .chosen(url): finish(url.path == path + "/out.txt" ? "chosen" : "wrong")
                case .cancelled: finish("cancelled")
                case .failed: finish("failed")
                }
            }
        case 4:
            panelEvent("show cancel")
            Platform.current.filePanels.open(PlatformOpenPanelRequest(), host: host) { result in
                switch result {
                case .chosen: finish("wrong")
                case .cancelled: finish("cancelled")
                case .failed: finish("failed")
                }
            }
        default:
            panelEvent("done " + results.joined(separator: ","))
            timer?.invalidate()
            exit(0)
        }
    }
