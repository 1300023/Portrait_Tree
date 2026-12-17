import AppKit
import UniformTypeIdentifiers
import WebKit

private struct Failure: LocalizedError {
    let message: String
    init(_ text: String) { message = text }
    var errorDescription: String? { message }
}

enum ExportNames {
    static func caption(_ settings: [String:Any]?) -> String {
        return ["inscription","year"].compactMap { settings?[$0] as? String }
            .joined(separator:" ").trimmingCharacters(in:.whitespacesAndNewlines)
            .components(separatedBy:CharacterSet(charactersIn:"/:")).joined(separator:"-")
    }

    static func file(_ cmd: String, _ settings: [String:Any]?) -> String {
        let ext = cmd=="3mf" ? "3mf" : "svg"
        let shape = settings?["shape"] as? String
        let cutout = settings?["backing"] as? Bool == false
        let forms = ["circle":"Шар","silhouette":"Силуэт","heart":"Сердце","oval":"Овал","tree":"Ёлочка","flake":"Снежинка"]
        let height = (settings?["height"] as? NSNumber).map { " \($0.intValue) мм" } ?? ""
        let title = (forms[shape ?? ""] ?? "Игрушка") + height + (cutout ? " без подложки" : "")
        let style = settings?["style"] as? String
        let label = style=="cameo" ? "барельеф" : (style=="classic" ? "классика" : "портрет")
        let patterns = ["braid":"плетёнка","knit":"вязаная косичка","cord":"витой шнур",
                        "pearls":"жемчуг","laurel":"лавровый венок","snow":"снежинки","flowers":"ромашки"]
        let rim = patterns[settings?["rim"] as? String ?? ""].map { " — " + $0 } ?? ""
        let caption = caption(settings)
        let personalized = caption.isEmpty ? "" : " — " + caption
        return title + personalized + rim + " — " + label + (cmd=="layers" ? " по высоте." : ".") + ext
    }

    // Create a separate directory for each run, even when titles coincide.
    static func folder(in parent: URL, settings: [String:Any]?) throws -> URL {
        let name = caption(settings)
        let base = "Слепок — " + (name.isEmpty ? "Варианты" : name)
        for index in 1...9999 {
            let suffix = index == 1 ? "" : " (\(index))"
            let url = parent.appendingPathComponent(base + suffix, isDirectory:true)
            do {
                try FileManager.default.createDirectory(at:url, withIntermediateDirectories:false)
                return url
            } catch CocoaError.fileWriteFileExists { continue }
        }
        throw Failure("Не удалось создать папку. Выберите другое расположение.")
    }
}

final class Worker {
    private let process = Process()
    private let input = Pipe()
    private let output = Pipe()
    let queue = DispatchQueue(label: "ru.slepok.worker", qos: .userInitiated)

    func start(root: URL) throws {
        process.executableURL = root.appendingPathComponent("relief-worker/relief-worker")
        process.standardOutput = output
        process.standardInput = input
        try process.run()
    }

    private func read(_ length: Int) throws -> Data {
        var data = Data()
        while data.count < length {
            guard let block = try output.fileHandleForReading.read(upToCount: length-data.count), !block.isEmpty
            else { throw Failure("Программа обработки завершилась. Перезапустите Слепок.") }
            data.append(block)
        }
        return data
    }

    func request(_ content: [String:Any], inputFile: URL?, save: URL?, angles: [URL] = []) throws -> [String:Any] {
        var query = content
        if content["cmd"] as? String == "variantFile" { query["cmd"] = content["format"] }
        if !angles.isEmpty {
            let count = (content["referenceCount"] as? Int) ?? 0
            guard angles.count + count <= 4 else {
                throw Failure("Можно добавить до четырёх ракурсов в общей сложности.")
            }
            query["angleFiles"] = try angles.map { url -> [String:String] in
                let bytes = try Data(contentsOf: url, options: .mappedIfSafe)
                guard bytes.count <= 50*1024*1024 else { throw Failure("Каждое фото должно быть до 50 МБ.") }
                return ["name":url.lastPathComponent,"data":bytes.base64EncodedString()]
            }
        }
        if let source = inputFile {
            let bytes = try Data(contentsOf: source, options: .mappedIfSafe)
            if bytes.count > 50*1024*1024 { throw Failure("Выберите фотографию размером до 50 МБ.") }
            query["data"] = bytes.base64EncodedString()
        }
        var packet = try JSONSerialization.data(withJSONObject: query, options: .withoutEscapingSlashes)
        packet.append(10)
        try input.fileHandleForWriting.write(contentsOf: packet)
        let count = try read(4).reduce(0) { ($0 << 8) | Int($1) }
        guard count < 256*1024*1024,
              var response = try JSONSerialization.jsonObject(with: read(count)) as? [String:Any]
        else { throw Failure("Ошибка чтения данных модели.") }
        if let dest = save, let encoded = response.removeValue(forKey: "output") as? String {
            guard let data = Data(base64Encoded: encoded) else { throw Failure("Ошибка экспорта файла.") }
            let options: Data.WritingOptions = content["cmd"] as? String == "variantFile" ? .withoutOverwriting : .atomic
            try data.write(to: dest, options: options)
            response["saved"] = dest.lastPathComponent
        }
        if let source = inputFile { response["name"] = source.lastPathComponent }
        return response
    }
    func stop() {
        try? input.fileHandleForWriting.close()
        if process.isRunning { process.terminate() }
    }
}

final class App: NSObject, NSApplicationDelegate, WKScriptMessageHandlerWithReply, WKNavigationDelegate {
    var window: NSWindow!
    var web: WKWebView!
    let worker = Worker()
    private var batchFolder: URL?
    private var lastBatch: URL?
    var dir: URL { Bundle.main.resourceURL! }

    func applicationDidFinishLaunching(_ notification: Notification) {
        signal(SIGPIPE, SIG_IGN)
        let main = NSMenu()
        let item = main.addItem(withTitle: "Слепок", action: nil, keyEquivalent: "")
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Скрыть Слепок",action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "Завершить Слепок",action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        item.submenu = appMenu
        let edit = NSMenu(title: "Правка")
        for (title,action,key) in [("Выделить всё","selectAll:","a"),("Скопировать","copy:","c"),("Вставить","paste:","v"),("Вырезать","cut:","x"),("Отменить","undo:","z")] {
            edit.addItem(withTitle:title, action:NSSelectorFromString(action),keyEquivalent:key)
        }
        main.addItem(withTitle:"Правка",action:nil,keyEquivalent:"").submenu = edit
        let windows = NSMenu(title: "Окно")
        windows.addItem(withTitle:"Свернуть",action:#selector(NSWindow.performMiniaturize(_:)),keyEquivalent:"m")
        windows.addItem(withTitle:"Закрыть",action:#selector(NSWindow.performClose(_:)),keyEquivalent:"w")
        main.addItem(withTitle:"Окно",action:nil,keyEquivalent:"").submenu = windows
        NSApp.mainMenu = main
        let area = NSScreen.main?.visibleFrame.size ?? NSSize(width:1360,height:910)
        let rect = NSRect(x:0,y:0,width:min(1370,area.width-46),height:min(870,area.height-70))
        window = NSWindow(contentRect:rect,styleMask:[.titled,.closable,.resizable,.miniaturizable],backing:.buffered,defer:false)
        let version = Bundle.main.object(forInfoDictionaryKey:"CFBundleShortVersionString") as? String
        window.title = "Слепок" + (version.map { " " + $0 } ?? "")
        window.contentMinSize = NSSize(width:950,height:635)
        window.isReleasedWhenClosed = false
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.userContentController.addScriptMessageHandler(self, contentWorld:.page, name:"engine")
        web = WKWebView(frame:rect,configuration:config)
        web.navigationDelegate = self
        window.contentView = web
        window.center()
        do {
            try worker.start(root:dir)
        } catch {
            NSAlert(error:error).runModal()
            NSApp.terminate(nil)
            return
        }
        let ui = dir.appendingPathComponent("ui")
        web.loadFileURL(ui.appendingPathComponent("index.html"),allowingReadAccessTo:ui)
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        #if CHECK_UI
        runTest()
        #endif
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(action.request.url?.isFileURL==true && action.request.url?.lastPathComponent=="index.html" ? .allow : .cancel)
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification:Notification) { worker.stop() }

    func userContentController(_ controller:WKUserContentController, didReceive message:WKScriptMessage, replyHandler: @escaping (Any?, String?)->Void) {
        guard message.frameInfo.isMainFrame, let body = message.body as? [String:Any], let cmd = body["cmd"] as? String else {
            replyHandler(nil,"Некорректная команда")
            return
        }
        func process(_ source: URL?, _ dest: URL?, angles: [URL] = []) {
            worker.queue.async { [self] in
                do {
                    let result = try worker.request(body,inputFile:source,save:dest,angles:angles)
                    DispatchQueue.main.async { replyHandler(result,nil) }
                } catch {
                    DispatchQueue.main.async { replyHandler(nil,error.localizedDescription) }
                }
            }
        }
        if cmd == "variantsFolder" {
            func choose(_ parent: URL) {
                do {
                    let folder = try ExportNames.folder(in:parent, settings:body["settings"] as? [String:Any])
                    self.batchFolder = folder
                    replyHandler(["folder":folder.lastPathComponent],nil)
                } catch { replyHandler(nil,error.localizedDescription) }
            }
            #if CHECK_UI
            if ProcessInfo.processInfo.environment["SLEPOK_VARIANTS"]=="1" {
                choose(URL(fileURLWithPath:"/tmp/slepok-tests",isDirectory:true))
                return
            }
            #endif
            let panel = NSOpenPanel()
            panel.title = "Сохранить варианты"
            panel.message = "В выбранной папке будет создана отдельная папка с макетами."
            panel.prompt = "Сохранить"
            panel.canChooseDirectories = true
            panel.canChooseFiles = false
            panel.canCreateDirectories = true
            panel.beginSheetModal(for: window) { answer in
                if answer == .OK, let url = panel.url { choose(url) }
                else { replyHandler(["cancelled":true],nil) }
            }
        } else if cmd == "variantFile" {
            guard let folder = batchFolder, let index = body["index"] as? Int,
                  (1...99).contains(index), let format = body["format"] as? String,
                  ["3mf","svg","layers"].contains(format) else {
                replyHandler(nil,"Сначала выберите папку для сохранения.")
                return
            }
            let name = String(format:"%02d — ",index) + ExportNames.file(format,body["settings"] as? [String:Any])
            process(nil,folder.appendingPathComponent(name))
        } else if cmd == "variantsDone" {
            lastBatch = batchFolder
            batchFolder = nil
            replyHandler([:],nil)
        } else if cmd == "revealVariants" {
            if let folder = lastBatch { NSWorkspace.shared.open(folder) }
            replyHandler([:],nil)
        } else if cmd=="open" || (cmd=="views" && body["angleFiles"]==nil) {
            let multi = cmd=="views"
            let panel = NSOpenPanel()
            panel.title = multi ? "Выберите дополнительные ракурсы того же человека" : "Выберите фотографию"
            panel.allowedContentTypes = [.image]
            panel.canChooseDirectories = false
            panel.allowsMultipleSelection = multi
            panel.beginSheetModal(for: window) { answer in
                if answer == .OK, let url = panel.url {
                    if multi { process(nil,nil,angles:panel.urls) } else { process(url,nil) }
                }
                else { replyHandler(["cancelled":true],nil) }
            }
        } else if ["3mf","svg","layers"].contains(cmd) {
            let panel = NSSavePanel()
            panel.title = "Сохранить макет"
            let ext = cmd=="3mf" ? "3mf" : "svg"
            panel.allowedContentTypes = [UTType(filenameExtension:ext) ?? .data]
            panel.canCreateDirectories = true
            panel.nameFieldStringValue = ExportNames.file(cmd, body["settings"] as? [String:Any])
            panel.beginSheetModal(for:window) { answer in
                if answer == .OK, let url = panel.url { process(nil,url) }
                else { replyHandler(["cancelled":true],nil) }
            }
        } else { process(nil,nil) }
    }
}

let application = NSApplication.shared
let delegate = App()
application.setActivationPolicy(.regular)
application.delegate = delegate
application.run()
