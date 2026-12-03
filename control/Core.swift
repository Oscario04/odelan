// Reglas de Jarvis Control. Aquí no hay nada de macOS: así se pueden probar con apps simuladas (Tests.swift).
//
// - Solo las apps de esta lista, que está en el código: agregar una obliga a compilar y a dar el permiso otra vez.
// - Leer una app permitida no pregunta. CADA acción (abrir, pulsar, escribir) pide permiso en una ventana de esta app.
// - Antes de preguntar y otra vez después del "Sí" se comprueba que nada haya cambiado desde que Jarvis leyó la app.
// - Nunca usa el mouse ni el teclado: activa exactamente el control aprobado, una sola vez.
import Foundation

struct AllowedApp: Equatable {
    let name: String
    let bundle: String
    let aliases: [String]
}

let allowedApps = [
    AllowedApp(name: "Notas", bundle: "com.apple.Notes", aliases: ["notes", "notas", "apple notes"]),
    AllowedApp(name: "Calculadora", bundle: "com.apple.calculator", aliases: ["calculator", "calculadora"]),
    AllowedApp(name: "TextEdit", bundle: "com.apple.TextEdit", aliases: ["textedit", "text edit", "editor de texto"]),
]

func folded(_ s: String) -> String {
    s.folding(options: [.caseInsensitive, .diacriticInsensitive], locale: nil).trimmingCharacters(in: .whitespacesAndNewlines)
}

func findApp(_ name: String) -> AllowedApp? {
    let wanted = folded(name)
    return allowedApps.first { folded($0.name) == wanted || $0.aliases.contains(wanted) }
}

// Lo que se sabe de un control en un momento dado
struct Info: Equatable {
    var role = ""
    var label = ""
    var enabled = true
    var secure = false     // contraseñas: ni se leen ni se tocan
    var editable = false
    var multiline = false
    var action = ""        // "press", "select" o "" (no se puede activar)
    var subrole = ""
}

/// Botones rojo, amarillo y verde de la ventana. macOS agrega y quita cosas dentro de ellos por su cuenta (por ejemplo,
/// las opciones para acomodar la ventana). No son parte de la app: ni se revisan ni se pueden pulsar.
let windowButtons: Set<String> = ["AXCloseButton", "AXMinimizeButton", "AXZoomButton", "AXFullScreenButton"]

protocol Node: AnyObject {
    func info() -> Info?            // nil = ya no existe
    func value() -> String
    func children() -> [Node]
    func pid() -> Int32
    func same(as other: Node) -> Bool
    func activate() -> Bool
    func append(_ text: String) -> Bool    // agrega al final, sin reemplazar nada
    func replace(_ text: String) -> Bool
}

protocol Desktop: AnyObject {
    var trusted: Bool { get }       // ¿tiene el permiso de Accesibilidad?
    var locked: Bool { get }
    func running(_ app: AllowedApp) -> Int32?   // solo si es la app auténtica de Apple
    func open(_ app: AllowedApp) -> Bool
    func window(_ pid: Int32) -> Node?
    func menuBar(_ pid: Int32) -> Node?
}

// Lo que se muestra al pedir permiso
struct Ask: Equatable {
    var app: String
    var verb: String
    var target: String
    var window = ""
    var text: String? = nil
    var old: String? = nil
    var risky = false
}

protocol Approver: AnyObject {
    func ask(_ request: Ask) -> Bool
}

struct Reply: Equatable {
    var ok: Bool
    var text: String
}

let riskyWords = try! NSRegularExpression(
    pattern: "elimin|borra|delete|papelera|trash|compart|share|envi|send|export|imprim|print|bloque|lock|cerrar|close|"
        + "restaur|revert|restore|vaciar|empty|reemplaz|replace|mover|move|guardar|save|duplic|renombr|rename|salir|quit|"
        + "invit|collab|colabor|publi|convert|cortar|cut|deshacer|undo|import|abrir|open|adjunt|attach|\\bAC\\b", options: [.caseInsensitive])
let blockedMenus: Set<String> = ["servicios", "services", "compartir", "share", "compartir…", "share…"]

func isRisky(_ s: String) -> Bool {
    let f = s.folding(options: .diacriticInsensitive, locale: nil)
    return riskyWords.firstMatch(in: f, range: NSRange(f.startIndex..., in: f)) != nil
}

/// Texto que se puede mostrar tal cual: sin caracteres invisibles ni de control, que podrían ocultar algo.
func checkedText(_ raw: String) -> String? {
    let text = raw.replacingOccurrences(of: "\r\n", with: "\n")
    guard !text.isEmpty, text.count <= 2000 else { return nil }
    for s in text.unicodeScalars where s != "\n" && s != "\t" {
        switch s.properties.generalCategory {
        case .control, .format, .surrogate, .privateUse, .unassigned, .lineSeparator, .paragraphSeparator: return nil
        default: break
        }
        if [0x034F, 0x115F, 0x1160, 0x3164, 0xFFA0, 0x2800].contains(Int(s.value)) { return nil }
    }
    return text
}

/// Una línea visible y recortada, para nombres de botones y ventanas (los puede haber puesto cualquiera).
func oneLine(_ raw: String, _ limit: Int) -> String {
    let visible = String(String.UnicodeScalarView(raw.unicodeScalars.map { s -> Unicode.Scalar in
        switch s.properties.generalCategory {
        case .control, .format, .lineSeparator, .paragraphSeparator, .privateUse, .unassigned, .surrogate: return " "
        default: return s
        }
    }))
    let clean = visible.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
    return clean.count <= limit ? clean : String(clean.prefix(limit - 1)) + "…"
}

final class Engine {
    static let maxNodes = 400, maxListed = 120, maxDepth = 16, lifetime: TimeInterval = 120

    private struct Entry { let node: Node; let info: Info; let name: String }
    private struct Snapshot {
        let number: Int, app: AllowedApp, pid: Int32, time: Date, title: String
        let window: Node?, print: [[String]], menu: Node?
        let entries: [Int: Entry]
    }

    private let desktop: Desktop, approver: Approver, now: () -> Date
    private let log: (String) -> Void, autoPause: () -> Void
    private var snapshot: Snapshot?
    private var counter = Int.random(in: 100...900)   // un número de antes de reiniciar no sirve después
    private var refusals: [Date] = []
    private let gate = NSLock()
    var isPaused: () -> Bool = { false }
    var settle: TimeInterval = 0.7

    init(desktop: Desktop, approver: Approver, now: @escaping () -> Date = Date.init,
         log: @escaping (String) -> Void = { _ in }, autoPause: @escaping () -> Void = {}) {
        self.desktop = desktop; self.approver = approver; self.now = now; self.log = log; self.autoPause = autoPause
    }

    /// alive: ¿quien lo pidió sigue conectado? Si se fue, su acción ya no se hace aunque la apruebes.
    func handle(_ request: [String: Any], alive: () -> Bool = { true }) -> Reply {
        let command = request["cmd"] as? String ?? ""
        if command == "estado" {
            return Reply(ok: true, text: "Accesibilidad: \(desktop.trusted ? "activada" : "FALTA activarla"). Control: "
                + "\(isPaused() ? "EN PAUSA" : "disponible"). Apps: \(allowedApps.map(\.name).joined(separator: ", ")).")
        }
        guard gate.try() else { return fail("Jarvis Control está ocupado con otra acción. No la repitas.") }
        defer { gate.unlock() }
        if let problem = unavailable() { return problem }
        switch command {
        case "leer":
            guard let app = findApp(request["app"] as? String ?? "") else { return notAllowed() }
            return (request["menus"] as? Bool ?? false) ? readMenus(app) : readWindow(app)
        case "abrir":
            guard let app = findApp(request["app"] as? String ?? "") else { return notAllowed() }
            return open(app, alive)
        case "pulsar":
            return act(request["id"] as? String ?? "", alive)
        case "escribir":
            return type(request["id"] as? String ?? "", request["texto"] as? String ?? "",
                        request["reemplazar"] as? Bool ?? false, alive)
        default:
            return fail("Esa orden no existe.")
        }
    }

    private func fail(_ text: String) -> Reply { Reply(ok: false, text: text) }
    private func notAllowed() -> Reply {
        fail("Solo puedo usar estas apps: \(allowedApps.map(\.name).joined(separator: ", ")). No intentes otra vía.")
    }
    private func unavailable() -> Reply? {
        if isPaused() { return fail("El control está EN PAUSA. Solo el usuario puede reanudarlo, desde el menú de Jarvis Control.") }
        if desktop.locked { return fail("La Mac está bloqueada: no puedo leer ni usar apps.") }
        if !desktop.trusted { return fail("Falta que el usuario active Accesibilidad para Jarvis Control (los pasos están en el README).") }
        return nil
    }

    // ------------------------------------------------------------ permiso
    /// nil = aprobado y todo sigue disponible
    private func permission(_ ask: Ask, _ alive: () -> Bool) -> Reply? {
        guard alive() else { return fail("La petición se canceló.") }
        let approved = approver.ask(ask)
        if !approved {
            snapshot = nil
            refusals = refusals.filter { now().timeIntervalSince($0) < 120 } + [now()]
            log("\(ask.verb) | \(ask.app) | NO autorizada")
            if refusals.count >= 3 {   // evita que insista hasta que se apruebe por cansancio
                refusals = []
                autoPause()
                return fail("El usuario no autorizó 3 acciones seguidas, así que el control quedó EN PAUSA. No insistas.")
            }
            return fail("El usuario NO autorizó esta acción. No insistas ni busques otra forma de hacerla.")
        }
        refusals = []
        let reply = stopped(alive)
        if reply != nil { log("\(ask.verb) | \(ask.app) | CANCELADA después del permiso | en pausa, bloqueada o desconectada") }
        return reply
    }

    /// Última comprobación, justo antes de actuar: revisar la pantalla puede tardar y quizá pausaste mientras tanto.
    private func stopped(_ alive: () -> Bool) -> Reply? {
        if !alive() { return fail("La petición se canceló antes de hacerse. No se hizo nada.") }
        return unavailable()
    }

    // ------------------------------------------------------------ leer
    private func walk(_ root: Node, _ pid: Int32) -> (nodes: [(Node, Info, Int)], complete: Bool) {
        var out: [(Node, Info, Int)] = [], complete = true
        func visit(_ node: Node, _ depth: Int) {
            if out.count >= Self.maxNodes || depth > Self.maxDepth { complete = false; return }
            // Paneles de otros procesos (p. ej. abrir o guardar archivos) quedan fuera
            guard node.pid() == pid, let info = node.info() else { return }
            // Solo los que están directamente en la ventana: un botón de la app con ese mismo tipo sí se revisa
            if depth == 1, info.role == "AXButton", windowButtons.contains(info.subrole) { return }
            out.append((node, info, depth))
            if !info.secure { for child in node.children() { visit(child, depth + 1) } }
        }
        visit(root, 0)
        return (out, complete)
    }

    /// Huella de todo lo que se ve en la ventana: si algo cambia, el permiso ya no vale.
    private func fingerprint(_ nodes: [(Node, Info, Int)]) -> [[String]] {
        nodes.map { node, i, depth in
            [i.role, "\(depth)", i.label, "\(i.enabled)", "\(i.secure)", "\(i.editable)", i.action, i.secure ? "" : node.value(), i.subrole]
        }
    }

    /// Qué cambió, para el registro: solo el tipo de control y el nombre del dato, NUNCA su contenido.
    private func difference(_ old: [[String]], _ new: [[String]]) -> String {
        let names = ["tipo", "nivel", "nombre", "activo", "secreto", "editable", "acción", "valor", "subtipo"]
        func role(_ r: String) -> String {
            r.hasPrefix("AX") && r.count <= 40 && r.allSatisfy { $0.isASCII && $0.isLetter } ? r : "otro"
        }
        func kind(_ f: [String]) -> String { role(f[0]) + (f.count > 8 && !f[8].isEmpty ? "/" + role(f[8]) : "") }
        var counts: [String: Int] = [:]
        for f in new { counts[kind(f), default: 0] += 1 }
        for f in old { counts[kind(f), default: 0] -= 1 }
        let moved = counts.filter { $0.value != 0 }.sorted { $0.key < $1.key }.prefix(6)
            .map { ($0.value > 0 ? "+" : "") + "\($0.value) \($0.key)" }.joined(separator: ", ")
        let sizes = (old.count == new.count ? "" : " (\(old.count) → \(new.count) elementos)") + (moved.isEmpty ? "" : " [\(moved)]")
        guard let i = (0..<min(old.count, new.count)).first(where: { old[$0] != new[$0] }) else { return "elementos" + sizes }
        guard old[i].count == names.count, new[i].count == names.count else { return "elementos" + sizes }
        let fields = names.indices.filter { old[i][$0] != new[i][$0] }.map { names[$0] }.joined(separator: ", ")
        let place = "posición \(i), nivel \(old[i][1]) → \(new[i][1])"
        return "\(kind(old[i])) → \(kind(new[i])): \(fields) (\(place))" + sizes
    }

    private func kind(_ i: Info) -> String {
        switch i.role {
        case "AXButton", "AXMenuButton", "AXPopUpButton": return "botón"
        case "AXCheckBox": return "casilla"
        case "AXRadioButton", "AXTab": return "opción"
        case "AXTextField", "AXComboBox": return "campo"
        case "AXTextArea": return "texto"
        case "AXRow", "AXCell": return "fila"
        case "AXStaticText": return "etiqueta"
        case "AXMenuItem": return "menú"
        default: return "control"
        }
    }

    private func readWindow(_ app: AllowedApp) -> Reply {
        snapshot = nil
        guard let pid = desktop.running(app) else { return fail("\(app.name) no está abierta. Usa mac_abrir.") }
        guard let window = desktop.window(pid), window.pid() == pid else {
            return fail("\(app.name) no tiene una ventana que pueda leer. Puedes probar sus menús.")
        }
        let (nodes, complete) = walk(window, pid)
        guard let title = nodes.first?.1.label else { return fail("No pude leer la ventana de \(app.name).") }
        counter += 1
        var entries: [Int: Entry] = [:], lines: [String] = [], used = 0, n = 0
        for (node, info, _) in nodes.dropFirst() {
            if info.secure { lines.append("(un campo de contraseña, oculto)"); continue }
            let usable = info.enabled && (!info.action.isEmpty || info.editable)
            let value = info.editable || info.role == "AXStaticText" ? node.value() : ""
            let name = oneLine(info.label, 100)
            if !usable && value.isEmpty { continue }
            if lines.count >= Self.maxListed { lines.append("(hay más controles que no caben en la lista)"); break }
            let shown = String(value.prefix(info.multiline ? 3000 : 200))
            let cut = shown.count < value.count ? " (recortado)" : ""
            var line = ""
            if usable {
                n += 1
                entries[n] = Entry(node: node, info: info, name: "\(kind(info)) «\(name.isEmpty ? "sin nombre" : name)»")
                line = "[s\(counter).\(n)] \(kind(info)) \"\(name)\""
            } else { line = "- \"\(name)\"" }
            if !value.isEmpty && value != info.label { line += " = \(shown)\(cut)" }
            used += line.count
            if used > 7000 { entries[n] = usable ? nil : entries[n]; lines.append("(el resto no cabe)"); break }
            lines.append(line)
        }
        snapshot = Snapshot(number: counter, app: app, pid: pid, time: now(), title: title, window: window,
                            print: complete ? fingerprint(nodes) : [], menu: nil, entries: entries)
        let warning = complete ? "" : "\n(La ventana es muy grande para comprobar que no cambie: solo puedo leerla.)"
        return Reply(ok: true, text: "App: \(app.name)\nVentana: \(oneLine(title, 120))\n" + lines.joined(separator: "\n") + warning)
    }

    private func readMenus(_ app: AllowedApp) -> Reply {
        snapshot = nil
        guard let pid = desktop.running(app) else { return fail("\(app.name) no está abierta. Usa mac_abrir.") }
        guard let bar = desktop.menuBar(pid), bar.pid() == pid else { return fail("No pude leer los menús de \(app.name).") }
        let window = desktop.window(pid)
        let seen = window.map { walk($0, pid) }
        counter += 1
        var entries: [Int: Entry] = [:], lines: [String] = [], n = 0
        // Se omiten los dos primeros: el menú  y el de la propia app (Ajustes, Servicios, Salir…)
        for top in bar.children().dropFirst(2) where top.pid() == pid {
            let topName = oneLine(top.info()?.label ?? "", 40)
            if topName.isEmpty || blockedMenus.contains(folded(topName)) { continue }
            for item in top.children().flatMap({ $0.children() }) where item.pid() == pid {
                guard let info = item.info(), info.enabled, info.action == "press", item.children().isEmpty,
                      !info.label.isEmpty, !blockedMenus.contains(folded(info.label)), n < Self.maxListed else { continue }
                n += 1
                let name = "\(topName) > \(oneLine(info.label, 60))"
                entries[n] = Entry(node: item, info: info, name: "menú «\(name)»")
                lines.append("[s\(counter).\(n)] \(name)")
            }
        }
        snapshot = Snapshot(number: counter, app: app, pid: pid, time: now(), title: seen?.nodes.first?.1.label ?? "",
                            window: window, print: seen.map { $0.complete ? fingerprint($0.nodes) : [] } ?? [["sin ventana"]],
                            menu: bar, entries: entries)
        return Reply(ok: true, text: "Menús de \(app.name):\n" + (lines.isEmpty ? "(ninguno disponible)" : lines.joined(separator: "\n")))
    }

    // ------------------------------------------------------------ actuar
    private let changed = "La pantalla cambió desde que la leí, así que NO hice nada. Vuelve a leer la app con mac_leer."

    private func lookup(_ id: String) -> (Snapshot, Entry)? {
        let parts = id.trimmingCharacters(in: CharacterSet(charactersIn: "[] ")).dropFirst().split(separator: ".")
        guard id.contains("s"), parts.count == 2, let s = Int(parts[0]), let n = Int(parts[1]),
              let snap = snapshot, snap.number == s, let entry = snap.entries[n] else { return nil }
        return (snap, entry)
    }

    /// nil = todo sigue exactamente igual que cuando se leyó. Si no, el motivo, sin contenido de la app.
    private func change(_ snap: Snapshot, _ entry: Entry) -> String? {
        if now().timeIntervalSince(snap.time) >= Self.lifetime { return "la lectura caducó" }
        if snap.print.isEmpty { return "ventana demasiado grande" }
        if desktop.running(snap.app) != snap.pid { return "la app se cerró o reinició" }
        guard entry.node.pid() == snap.pid, let info = entry.node.info() else { return "el control ya no existe" }
        if info != entry.info || !info.enabled || info.secure { return "cambió el control" }
        if let old = snap.window {
            guard let current = desktop.window(snap.pid) else { return "ya no hay ventana" }
            if !current.same(as: old) { return "otra ventana" }
            let (nodes, complete) = walk(current, snap.pid)
            if !complete { return "ventana demasiado grande" }
            let print = fingerprint(nodes)
            if print != snap.print { return difference(snap.print, print) }
            if snap.menu == nil { return nodes.contains { $0.0.same(as: entry.node) } ? nil : "macOS cambió la identidad del control" }
        } else if desktop.window(snap.pid) != nil { return "apareció una ventana" }
        guard let bar = snap.menu, let current = desktop.menuBar(snap.pid), current.same(as: bar) else { return "cambió el menú" }
        let found = current.children().dropFirst(2).contains { top in
            top.children().flatMap { $0.children() }.contains { $0.same(as: entry.node) }
        }
        return found ? nil : "cambió el menú"
    }

    /// Toda cancelación queda en el registro, también las que pasan después de tu "Sí".
    private func cancelled(_ snap: Snapshot, _ entry: Entry, _ verb: String, _ moment: String) -> Reply? {
        guard let why = change(snap, entry) else { return nil }
        snapshot = nil
        log("\(verb) | \(snap.app.name) | \(entry.info.role) | CANCELADA \(moment) | \(why)")
        return fail(changed)
    }

    private func finish(_ text: String, _ app: AllowedApp) -> Reply {
        snapshot = nil
        if settle > 0 { Thread.sleep(forTimeInterval: settle) }
        let after = readWindow(app)
        return Reply(ok: true, text: text + "\n\n" + after.text)
    }

    private func open(_ app: AllowedApp, _ alive: () -> Bool) -> Reply {
        let ask = Ask(app: app.name, verb: "Abrir", target: "la app \(app.name)")
        if let refused = permission(ask, alive) { return refused }
        let done = desktop.open(app)
        log("Abrir | \(app.name) | \(done ? "hecha" : "falló")")
        return done ? finish("\(app.name) está abierta.", app) : fail("No pude abrir \(app.name).")
    }

    private func act(_ id: String, _ alive: () -> Bool) -> Reply {
        guard let (snap, entry) = lookup(id) else { return fail("Ese número no es de la última lectura. Usa mac_leer otra vez.") }
        guard !entry.info.action.isEmpty else { return fail("Ese control no se puede pulsar.") }
        if let reply = cancelled(snap, entry, entry.info.action == "select" ? "Seleccionar" : "Pulsar", "antes de preguntar") { return reply }
        let verb = entry.info.action == "select" ? "Seleccionar" : "Pulsar"
        let ask = Ask(app: snap.app.name, verb: verb, target: entry.name, window: oneLine(snap.title, 120),
                      risky: isRisky(entry.name) || entry.info.label.isEmpty)
        if let refused = permission(ask, alive) { return refused }
        if let reply = cancelled(snap, entry, verb, "después del permiso") { return reply }
        if let reply = stopped(alive) {
            log("\(ask.verb) | \(snap.app.name) | CANCELADA después del permiso | en pausa, bloqueada o desconectada")
            return reply
        }
        let done = entry.node.activate()   // una sola vez: si falla, no se reintenta
        log("\(verb) | \(snap.app.name) | \(entry.info.role) | \(done ? "hecha" : "sin confirmar")")
        return done ? finish("Hecho: \(verb.lowercased()) \(entry.name).", snap.app)
            : finish("macOS no confirmó la acción. Pudo haberse hecho: revisa la ventana antes de repetirla.", snap.app)
    }

    private func type(_ id: String, _ raw: String, _ replacing: Bool, _ alive: () -> Bool) -> Reply {
        guard let (snap, entry) = lookup(id) else { return fail("Ese número no es de la última lectura. Usa mac_leer otra vez.") }
        guard entry.info.editable, !entry.info.secure else { return fail("Ahí no puedo escribir.") }
        guard let text = checkedText(raw) else {
            return fail("El texto está vacío, pasa de 2000 caracteres o tiene caracteres invisibles. No escribí nada.")
        }
        if replacing && entry.info.multiline {
            return fail("No reemplazo documentos ni notas completas, para no borrar nada. Solo puedo agregar texto al final.")
        }
        if !entry.info.multiline && text.contains(where: \.isNewline) { return fail("Ese campo es de una sola línea.") }
        if let reply = cancelled(snap, entry, "Escribir", "antes de preguntar") { return reply }
        let before = entry.node.value()
        let ask = Ask(app: snap.app.name, verb: replacing ? "Reemplazar el texto" : "Agregar texto al final",
                      target: entry.name, window: oneLine(snap.title, 120), text: text,
                      old: replacing ? before : nil, risky: replacing && !before.isEmpty)
        if let refused = permission(ask, alive) { return refused }
        if let reply = cancelled(snap, entry, ask.verb, "después del permiso") { return reply }
        if let reply = stopped(alive) {
            log("\(ask.verb) | \(snap.app.name) | CANCELADA después del permiso | en pausa, bloqueada o desconectada")
            return reply
        }
        let done = replacing ? entry.node.replace(text) : entry.node.append(text)
        let confirmed = done && entry.node.value() == (replacing ? text : before + text)
        log("\(ask.verb) | \(snap.app.name) | \(entry.info.role) | \(confirmed ? "hecha" : "sin confirmar")")
        return finish(confirmed ? "Texto escrito y comprobado."
            : "No pude confirmar que el texto quedara bien. Revisa la ventana antes de repetirlo.", snap.app)
    }
}
