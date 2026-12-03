// Jarvis Control: ícono en la barra de menús, ventana de permiso, atajo para detener y conexión local con Jarvis.
import AppKit
import ApplicationServices
import Carbon.HIToolbox
import Darwin

let dataDir = NSHomeDirectory() + "/jarvis/data"
let socketPath = dataDir + "/control.sock"
let logPath = dataDir + "/logs/control.log"
let shortcutName = "⌃⌥⌘J"

// ------------------------------------------------------------------ ventana de permiso
/// No activa Jarvis Control, para no quitarle el foco a la app. No responde a Enter ni a Espacio, y "Permitir"
/// tarda un momento en activarse: así no se aprueba por accidente.
final class PermissionPanel: NSPanel {
    var decide: ((Bool) -> Void)?
    let allow = NSButton(title: "Permitir", target: nil, action: nil)
    private let deny = NSButton(title: "No", target: nil, action: nil)
    private let countdown = NSTextField(labelWithString: "")

    override var canBecomeKey: Bool { false }

    init(_ ask: Ask) {
        super.init(contentRect: NSRect(x: 0, y: 0, width: 460, height: 10),
                   styleMask: [.titled, .nonactivatingPanel], backing: .buffered, defer: false)
        title = "Jarvis Control"
        level = .modalPanel
        isFloatingPanel = true
        hidesOnDeactivate = false
        isMovable = false
        isReleasedWhenClosed = false
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]

        let stack = NSStackView()
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 10
        stack.edgeInsets = NSEdgeInsets(top: 18, left: 20, bottom: 18, right: 20)

        func label(_ text: String, size: CGFloat = 13, bold: Bool = false, color: NSColor = .labelColor) -> NSTextField {
            let f = NSTextField(wrappingLabelWithString: text)
            f.font = bold ? .boldSystemFont(ofSize: size) : .systemFont(ofSize: size)
            f.textColor = color
            f.isSelectable = false
            f.preferredMaxLayoutWidth = 420
            return f
        }
        func box(_ title: String, _ text: String) {
            let lines = text.split(separator: "\n", omittingEmptySubsequences: false).reduce(0) { $0 + 1 + $1.count / 48 }
            let long = lines > 12
            stack.addArrangedSubview(label(title + (long ? " Desplázate para verlo completo ↓" : ""), size: 12,
                                           bold: long, color: long ? .labelColor : .secondaryLabelColor))
            let scroll = NSTextView.scrollableTextView(), view = scroll.documentView as! NSTextView
            view.string = text
            view.isEditable = false
            view.isSelectable = false
            view.isRichText = false
            view.font = .monospacedSystemFont(ofSize: 12, weight: .regular)
            view.textContainerInset = NSSize(width: 6, height: 6)
            scroll.borderType = .lineBorder
            scroll.scrollerStyle = .legacy      // barra siempre visible: se nota si hay más texto
            scroll.autohidesScrollers = false
            scroll.hasVerticalScroller = long
            scroll.translatesAutoresizingMaskIntoConstraints = false
            stack.addArrangedSubview(scroll)
            scroll.widthAnchor.constraint(equalToConstant: 420).isActive = true
            scroll.heightAnchor.constraint(equalToConstant: min(220, CGFloat(lines) * 16 + 18)).isActive = true
        }

        stack.addArrangedSubview(label("Jarvis quiere usar \(ask.app)", size: 17, bold: true))
        if ask.risky { stack.addArrangedSubview(label("⚠️ Acción delicada. Revísala bien.", bold: true, color: .systemOrange)) }
        stack.addArrangedSubview(label("\(ask.verb): \(ask.target)", size: 14, bold: true))
        if !ask.window.isEmpty { stack.addArrangedSubview(label("Ventana: \(ask.window)", color: .secondaryLabelColor)) }
        if let old = ask.old { box("Texto actual, que se va a perder:", old.isEmpty ? "(vacío)" : String(old.prefix(4000))) }
        if let text = ask.text { box("Texto que se va a escribir (\(text.count) caracteres):", text) }

        countdown.font = .monospacedDigitSystemFont(ofSize: 12, weight: .regular)
        countdown.textColor = .secondaryLabelColor
        for (button, action) in [(deny, #selector(no)), (allow, #selector(yes))] {
            button.target = self
            button.action = action
            button.bezelStyle = .rounded
            button.controlSize = .large
            button.refusesFirstResponder = true
            button.keyEquivalent = ""
        }
        allow.isEnabled = false
        let space = NSView()
        space.setContentHuggingPriority(.defaultLow, for: .horizontal)
        let row = NSStackView(views: [countdown, space, deny, allow])
        row.spacing = 10
        stack.addArrangedSubview(row)
        row.widthAnchor.constraint(equalToConstant: 420).isActive = true

        contentView = stack
        stack.widthAnchor.constraint(equalToConstant: 460).isActive = true
        stack.layoutSubtreeIfNeeded()
        setContentSize(stack.fittingSize)
        tick(60)
    }

    func tick(_ seconds: Int) { countdown.stringValue = "Se cancela en \(seconds) s · \(shortcutName) detiene todo" }

    func present() {
        if let area = (NSScreen.main ?? NSScreen.screens.first)?.visibleFrame {
            setFrameTopLeftPoint(NSPoint(x: area.midX - frame.width / 2, y: area.maxY - 40))
        }
        orderFrontRegardless()
        NSSound(named: "Ping")?.play()
        DispatchQueue.main.asyncAfter(deadline: .now() + 1) { [weak self] in self?.allow.isEnabled = true }
    }

    @objc private func yes() { decide?(true) }
    @objc private func no() { decide?(false) }
}

final class PanelApprover: Approver {
    private var current: ((Bool) -> Void)?   // solo se usa en el hilo principal

    func ask(_ request: Ask) -> Bool {
        let done = DispatchSemaphore(value: 0)
        var result = false
        DispatchQueue.main.async {
            let panel = PermissionPanel(request)
            var left = 60, finished = false
            var timer: Timer?
            let finish: (Bool) -> Void = { answer in
                guard !finished else { return }
                finished = true
                timer?.invalidate()
                self.current = nil
                panel.orderOut(nil)
                result = answer
                done.signal()
            }
            panel.decide = finish
            self.current = finish
            let t = Timer(timeInterval: 1, repeats: true) { _ in
                left -= 1
                left <= 0 ? finish(false) : panel.tick(left)
            }
            timer = t
            RunLoop.main.add(t, forMode: .common)
            panel.present()
        }
        done.wait()
        return result
    }

    func cancel() { current?(false) }
}

// ------------------------------------------------------------------ conexión local con Jarvis
final class Server {
    private let engine: Engine, queue = DispatchQueue(label: "jarvis.control", attributes: .concurrent)
    private let slots = DispatchSemaphore(value: 4)
    init(_ engine: Engine) { self.engine = engine }

    func start() -> Bool {
        let fd = socket(AF_UNIX, SOCK_STREAM, 0)
        guard fd >= 0 else { return false }
        var address = sockaddr_un()
        address.sun_family = sa_family_t(AF_UNIX)
        let bytes = Array(socketPath.utf8)
        guard bytes.count < MemoryLayout.size(ofValue: address.sun_path) else { return false }
        withUnsafeMutableBytes(of: &address.sun_path) { $0.copyBytes(from: bytes) }
        unlink(socketPath)
        let old = umask(0o177)      // solo tu usuario puede conectarse, desde que se crea
        let bound = withUnsafePointer(to: &address) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(fd, $0, socklen_t(MemoryLayout<sockaddr_un>.size)) }
        }
        umask(old)
        guard bound == 0, listen(fd, 8) == 0 else { close(fd); return false }
        Thread.detachNewThread { [self] in
            while true {
                let client = accept(fd, nil, nil)
                if client < 0 { Thread.sleep(forTimeInterval: 0.2); continue }
                guard slots.wait(timeout: .now()) == .success else { close(client); continue }
                queue.async {
                    self.serve(client)
                    close(client)
                    self.slots.signal()
                }
            }
        }
        return true
    }

    private func serve(_ fd: Int32) {
        var on: Int32 = 1, timeout = timeval(tv_sec: 5, tv_usec: 0)
        setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &on, socklen_t(MemoryLayout<Int32>.size))
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, socklen_t(MemoryLayout<timeval>.size))
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, socklen_t(MemoryLayout<timeval>.size))
        guard Peer.allowed(fd) else {
            record("Conexión rechazada: no es el servidor de Jarvis")
            reply(fd, Reply(ok: false, text: "Conexión rechazada: solo puede usarla el servidor de Jarvis."))
            return
        }
        var data = Data(), chunk = [UInt8](repeating: 0, count: 8192)
        while !data.contains(10) {
            let n = recv(fd, &chunk, chunk.count, 0)
            guard n > 0, data.count + n <= 65_536 else { return }
            data.append(contentsOf: chunk[0..<n])
        }
        guard let line = data.split(separator: 10).first,
              let request = (try? JSONSerialization.jsonObject(with: line)) as? [String: Any] else {
            reply(fd, Reply(ok: false, text: "Petición inválida."))
            return
        }
        reply(fd, engine.handle(request) {
            var byte: UInt8 = 0
            let n = recv(fd, &byte, 1, MSG_PEEK | MSG_DONTWAIT)
            return n > 0 || (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK))
        })
    }

    private func reply(_ fd: Int32, _ r: Reply) {
        guard var data = try? JSONSerialization.data(withJSONObject: ["ok": r.ok, "text": r.text]) else { return }
        data.append(10)
        data.withUnsafeBytes { raw in
            var sent = 0
            while sent < raw.count {
                let n = send(fd, raw.baseAddress! + sent, raw.count - sent, 0)
                if n <= 0 { return }
                sent += n
            }
        }
    }
}

private let logLock = NSLock()
/// Solo fecha, acción, app y resultado: nunca textos, títulos ni nombres de botones.
func record(_ line: String) {
    logLock.lock()
    defer { logLock.unlock() }
    let fd = open(logPath, O_WRONLY | O_CREAT | O_APPEND | O_NOFOLLOW, 0o600)
    guard fd >= 0 else { return }
    let text = ISO8601DateFormatter().string(from: Date()) + " | " + line + "\n"
    _ = text.withCString { write(fd, $0, strlen($0)) }
    close(fd)
}

// ------------------------------------------------------------------ app
final class Delegate: NSObject, NSApplicationDelegate, NSMenuDelegate {
    private let approver = PanelApprover(), desktop = MacDesktop()
    private var engine: Engine!, server: Server!
    private var item: NSStatusItem!
    private let pauseLock = NSLock()
    private var pausedValue = UserDefaults.standard.bool(forKey: "paused")   // se recuerda al reiniciar
    private var listening = false

    private var paused: Bool { pauseLock.lock(); defer { pauseLock.unlock() }; return pausedValue }

    private func setPaused(_ value: Bool) {
        pauseLock.lock()
        pausedValue = value
        pauseLock.unlock()
        UserDefaults.standard.set(value, forKey: "paused")
        record(value ? "Control en pausa" : "Control reanudado por el usuario")
        DispatchQueue.main.async {
            if value { self.approver.cancel() }
            self.icon()
        }
    }

    func applicationDidFinishLaunching(_ n: Notification) {
        if NSRunningApplication.runningApplications(withBundleIdentifier: Bundle.main.bundleIdentifier ?? "").count > 1 {
            NSApp.terminate(nil)   // ya hay una abierta
            return
        }
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        let menu = NSMenu()
        menu.delegate = self
        item.menu = menu
        engine = Engine(desktop: desktop, approver: approver, log: record, autoPause: { [weak self] in self?.setPaused(true) })
        engine.isPaused = { [weak self] in self?.paused ?? true }
        server = Server(engine)
        listening = server.start()
        hotkey()
        icon()
    }

    func applicationWillTerminate(_ n: Notification) { if listening { unlink(socketPath) } }

    private func icon() {
        let name = paused ? "pause.circle.fill" : desktop.trusted ? "hand.raised.circle.fill" : "exclamationmark.circle"
        item.button?.image = NSImage(systemSymbolName: name, accessibilityDescription: "Jarvis Control")
        item.button?.title = paused ? " Pausado" : ""
        item.button?.imagePosition = .imageLeading
    }

    func menuNeedsUpdate(_ menu: NSMenu) {
        icon()
        menu.removeAllItems()
        let ready = listening && desktop.trusted
        menu.addItem(withTitle: !listening ? "No pude iniciar la conexión con Jarvis" : paused ? "Control en pausa"
            : ready ? "Listo: cada acción pide tu permiso" : "Falta activar Accesibilidad", action: nil, keyEquivalent: "")
        menu.addItem(withTitle: "Apps: " + allowedApps.map(\.name).joined(separator: ", "), action: nil, keyEquivalent: "")
        menu.addItem(.separator())
        let toggle = menu.addItem(withTitle: paused ? "Reanudar control" : "Detener control (\(shortcutName))",
                                  action: #selector(togglePause), keyEquivalent: "")
        toggle.target = self
        if !desktop.trusted {
            menu.addItem(withTitle: "Activar Accesibilidad…", action: #selector(requestAccess), keyEquivalent: "").target = self
        }
        menu.addItem(withTitle: "Ver registro", action: #selector(showLog), keyEquivalent: "").target = self
        menu.addItem(.separator())
        menu.addItem(withTitle: "Salir de Jarvis Control", action: #selector(quit), keyEquivalent: "").target = self
    }

    @objc private func togglePause() { setPaused(!paused) }
    @objc private func quit() { approver.cancel(); NSApp.terminate(nil) }
    @objc private func showLog() { NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: logPath)]) }
    @objc private func requestAccess() {
        _ = AXIsProcessTrustedWithOptions(["AXTrustedCheckOptionPrompt": true] as CFDictionary)
    }

    /// El atajo SOLO detiene. Reanudar se hace con clic en el menú.
    private func hotkey() {
        var kind = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(), { _, _, context in
            Unmanaged<Delegate>.fromOpaque(context!).takeUnretainedValue().setPaused(true)
            return noErr
        }, 1, &kind, Unmanaged.passUnretained(self).toOpaque(), nil)
        var ref: EventHotKeyRef?
        let status = RegisterEventHotKey(UInt32(kVK_ANSI_J), UInt32(controlKey | optionKey | cmdKey),
                                         EventHotKeyID(signature: 0x4A525653, id: 1), GetApplicationEventTarget(), 0, &ref)
        if status != noErr { record("El atajo \(shortcutName) no está disponible; usa el menú para detener") }
    }
}

@main struct Main {
    static func main() {
        let app = NSApplication.shared, delegate = Delegate()
        app.setActivationPolicy(.accessory)
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
    }
}
