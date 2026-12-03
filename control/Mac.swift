// Conexión real con macOS: Accesibilidad, identidad de las apps y quién puede conectarse a Jarvis Control.
import AppKit
import ApplicationServices
import Darwin
import Security

private func copy(_ e: AXUIElement, _ name: String) -> CFTypeRef? {
    var v: CFTypeRef?
    return AXUIElementCopyAttributeValue(e, name as CFString, &v) == .success ? v : nil
}

private func string(_ e: AXUIElement, _ name: String) -> String {
    guard let v = copy(e, name) else { return "" }
    if let s = v as? String { return s }
    if let a = v as? NSAttributedString { return a.string }
    if let n = v as? NSNumber { return n.stringValue }
    return ""
}

private func element(_ v: CFTypeRef?) -> AXUIElement? {
    guard let v, CFGetTypeID(v) == AXUIElementGetTypeID() else { return nil }
    return (v as! AXUIElement)
}

private func settable(_ e: AXUIElement, _ name: String) -> Bool {
    var ok: DarwinBoolean = false
    return AXUIElementIsAttributeSettable(e, name as CFString, &ok) == .success && ok.boolValue
}

final class MacNode: Node {
    let e: AXUIElement
    init(_ e: AXUIElement) {
        self.e = e
        AXUIElementSetMessagingTimeout(e, 2)   // una app trabada no bloquea a Jarvis Control
    }

    func pid() -> Int32 {
        var p: pid_t = 0
        return AXUIElementGetPid(e, &p) == .success ? p : -1
    }

    func same(as other: Node) -> Bool { (other as? MacNode).map { CFEqual($0.e, e) } ?? false }

    func children() -> [Node] { (copy(e, kAXChildrenAttribute) as? [AXUIElement] ?? []).map(MacNode.init) }

    func info() -> Info? {
        let role = string(e, kAXRoleAttribute)
        guard !role.isEmpty else { return nil }
        var i = Info(role: role)
        i.subrole = string(e, kAXSubroleAttribute)
        i.secure = i.subrole == kAXSecureTextFieldSubrole
        if i.secure { return i }
        i.enabled = (copy(e, kAXEnabledAttribute) as? Bool) ?? true
        i.multiline = role == kAXTextAreaRole
        if [kAXTextFieldRole, kAXTextAreaRole, kAXComboBoxRole].contains(role) {
            i.editable = settable(e, kAXSelectedTextAttribute) || settable(e, kAXValueAttribute)
        }
        for name in [kAXTitleAttribute, kAXDescriptionAttribute, kAXPlaceholderValueAttribute, kAXHelpAttribute] where i.label.isEmpty {
            i.label = string(e, name)
        }
        if i.label.isEmpty && role == kAXStaticTextRole { i.label = string(e, kAXValueAttribute) }
        if i.label.isEmpty && [kAXRowRole, kAXCellRole].contains(role) { i.label = texts(e, 4).joined(separator: " · ") }

        var names: CFArray?
        let actions = AXUIElementCopyActionNames(e, &names) == .success ? (names as? [String] ?? []) : []
        if !i.editable && actions.contains(kAXPressAction) { i.action = "press" }
        else if [kAXRowRole, kAXCellRole].contains(role) && settable(e, kAXSelectedAttribute) { i.action = "select" }
        return i
    }

    private func texts(_ e: AXUIElement, _ depth: Int) -> [String] {
        guard depth > 0 else { return [] }
        var out: [String] = []
        for c in (copy(e, kAXChildrenAttribute) as? [AXUIElement] ?? []).prefix(8) {
            let role = string(c, kAXRoleAttribute)
            if role == kAXStaticTextRole { out.append(string(c, kAXValueAttribute)) }
            else if role != kAXTextFieldRole || string(c, kAXSubroleAttribute) != kAXSecureTextFieldSubrole { out += texts(c, depth - 1) }
            if out.count >= 3 { break }
        }
        return Array(out.filter { !$0.isEmpty }.prefix(3))
    }

    func value() -> String {
        string(e, kAXSubroleAttribute) == kAXSecureTextFieldSubrole ? "" : string(e, kAXValueAttribute)
    }

    func activate() -> Bool {
        guard let i = info() else { return false }
        switch i.action {
        case "press": return AXUIElementPerformAction(e, kAXPressAction as CFString) == .success
        case "select": return AXUIElementSetAttributeValue(e, kAXSelectedAttribute as CFString, kCFBooleanTrue) == .success
        default: return false
        }
    }

    /// Pone el cursor al final, COMPRUEBA que no haya nada seleccionado (para no reemplazarlo) e inserta el texto.
    func append(_ text: String) -> Bool {
        AXUIElementSetAttributeValue(e, kAXFocusedAttribute as CFString, kCFBooleanTrue)
        let end = (value() as NSString).length
        var range = CFRange(location: end, length: 0)
        guard let target = AXValueCreate(.cfRange, &range),
              AXUIElementSetAttributeValue(e, kAXSelectedTextRangeAttribute as CFString, target) == .success,
              let current = copy(e, kAXSelectedTextRangeAttribute), CFGetTypeID(current) == AXValueGetTypeID() else { return false }
        var now = CFRange(location: -1, length: -1)
        guard AXValueGetValue(current as! AXValue, .cfRange, &now), now.location == end, now.length == 0 else { return false }
        return AXUIElementSetAttributeValue(e, kAXSelectedTextAttribute as CFString, text as CFString) == .success
    }

    func replace(_ text: String) -> Bool {
        AXUIElementSetAttributeValue(e, kAXValueAttribute as CFString, text as CFString) == .success
    }
}

final class MacDesktop: Desktop {
    var trusted: Bool { AXIsProcessTrusted() }

    var locked: Bool {
        guard let s = CGSessionCopyCurrentDictionary() as? [String: Any] else { return true }
        return (s["CGSSessionScreenIsLocked"] as? Bool ?? false) || !(s[kCGSessionOnConsoleKey as String] as? Bool ?? false)
    }

    /// La app tiene que estar firmada por Apple: otra que solo use el mismo nombre o identificador no sirve.
    private func genuine(_ app: AllowedApp, _ pid: Int32) -> Bool {
        var code: SecCode?, rule: SecRequirement?
        return SecCodeCopyGuestWithAttributes(nil, [kSecGuestAttributePid: pid] as CFDictionary, [], &code) == errSecSuccess
            && SecRequirementCreateWithString("anchor apple and identifier \"\(app.bundle)\"" as CFString, [], &rule) == errSecSuccess
            && code.map { SecCodeCheckValidity($0, [], rule) == errSecSuccess } ?? false
    }

    func running(_ app: AllowedApp) -> Int32? {
        NSRunningApplication.runningApplications(withBundleIdentifier: app.bundle)
            .first { !$0.isTerminated && genuine(app, $0.processIdentifier) }?.processIdentifier
    }

    func open(_ app: AllowedApp) -> Bool {
        guard let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: app.bundle),
              url.resolvingSymlinksInPath().path.hasPrefix("/System/") else { return false }
        NSWorkspace.shared.openApplication(at: url, configuration: NSWorkspace.OpenConfiguration(), completionHandler: nil)
        for _ in 0..<40 {
            Thread.sleep(forTimeInterval: 0.2)
            if let pid = running(app), window(pid) != nil { return true }
        }
        return running(app) != nil
    }

    private func app(_ pid: Int32) -> AXUIElement {
        let e = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(e, 2)
        return e
    }

    func window(_ pid: Int32) -> Node? {
        let a = app(pid)
        for name in [kAXFocusedWindowAttribute, kAXMainWindowAttribute] {
            if let w = element(copy(a, name)) { return MacNode(w) }
        }
        return (copy(a, kAXWindowsAttribute) as? [AXUIElement])?.first.map(MacNode.init)
    }

    func menuBar(_ pid: Int32) -> Node? { element(copy(app(pid), kAXMenuBarAttribute)).map(MacNode.init) }
}

// ------------------------------------------------------------------ quién puede conectarse
/// Solo el servidor de Jarvis que arranca macOS (com.jarvis.server). Se comprueba en cada conexión:
/// el mismo usuario, el Python de Jarvis y que sea ese servicio o su hijo directo. Los comandos que ejecuta
/// Jarvis (hijos de ese Python) y otros programas quedan fuera.
enum Peer {
    static func allowed(_ fd: Int32) -> Bool {
        var uid: uid_t = 0, gid: gid_t = 0, pid: pid_t = 0, size = socklen_t(MemoryLayout<pid_t>.size)
        guard getpeereid(fd, &uid, &gid) == 0, uid == getuid(),
              getsockopt(fd, SOL_LOCAL, LOCAL_PEERPID, &pid, &size) == 0, pid > 1, let job = jobPid() else { return false }
        return isServer(path: path(pid), pid: pid, parent: parent(pid), job: job, home: NSHomeDirectory())
    }

    static func isServer(path: String, pid: Int32, parent: Int32, job: Int32, home: String) -> Bool {
        path.hasPrefix(home + "/.local/share/uv/python/cpython-3.12") && path.hasSuffix("/bin/python3.12")
            && job > 1 && (pid == job || parent == job)
    }

    private static func path(_ pid: pid_t) -> String {
        var buffer = [CChar](repeating: 0, count: 4096)
        return proc_pidpath(pid, &buffer, UInt32(buffer.count)) > 0 ? String(cString: buffer) : ""
    }

    private static func parent(_ pid: pid_t) -> pid_t {
        var info = proc_bsdinfo()
        let size = Int32(MemoryLayout<proc_bsdinfo>.size)
        return proc_pidinfo(pid, PROC_PIDTBSDINFO, 0, &info, size) == size ? pid_t(info.pbi_ppid) : -1
    }

    private static func jobPid() -> Int32? {
        let p = Process(), out = Pipe()
        p.executableURL = URL(fileURLWithPath: "/bin/launchctl")
        p.arguments = ["print", "gui/\(getuid())/com.jarvis.server"]
        p.standardOutput = out
        p.standardError = FileHandle.nullDevice
        guard (try? p.run()) != nil else { return nil }
        let text = String(decoding: out.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
        p.waitUntilExit()
        // Solo la línea "pid = N" del propio servicio (un nivel de sangría)
        return text.split(separator: "\n").first { $0.hasPrefix("\tpid = ") }.flatMap { Int32($0.dropFirst(7)) }
    }
}
