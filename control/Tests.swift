// Pruebas de las reglas con apps simuladas. No usa Accesibilidad ni toca ninguna app real.
import Foundation

final class FakeNode: Node {
    var i: Info, v: String, kids: [FakeNode], p: Int32
    var alive = true, activated = 0, works = true, onActivate: () -> Void = {}
    init(_ role: String, _ label: String = "", value: String = "", pid: Int32 = 10, action: String = "", editable: Bool = false,
         multiline: Bool = false, secure: Bool = false, enabled: Bool = true, _ kids: [FakeNode] = []) {
        i = Info(role: role, label: label, enabled: enabled, secure: secure, editable: editable, multiline: multiline, action: action)
        v = value; self.kids = kids; p = pid
    }
    func info() -> Info? { alive ? i : nil }
    func value() -> String { v }
    func children() -> [Node] { kids }
    func pid() -> Int32 { p }
    func same(as other: Node) -> Bool { self === other }
    func activate() -> Bool { activated += 1; onActivate(); return works }
    func append(_ t: String) -> Bool { if works { v += t }; return works }
    func replace(_ t: String) -> Bool { if works { v = t }; return works }
}

final class FakeDesktop: Desktop {
    var trusted = true, locked = false, pids: [String: Int32] = [:], opened: [String] = []
    var win: FakeNode?, bar: FakeNode?
    func running(_ app: AllowedApp) -> Int32? { pids[app.bundle] }
    func open(_ app: AllowedApp) -> Bool { opened.append(app.bundle); pids[app.bundle] = 10; return true }
    func window(_ pid: Int32) -> Node? { win }
    func menuBar(_ pid: Int32) -> Node? { bar }
}

final class FakeApprover: Approver {
    var answer = true, asks: [Ask] = [], during: () -> Void = {}
    func ask(_ r: Ask) -> Bool { asks.append(r); during(); return answer }
}

var failures = 0
func check(_ name: String, _ ok: Bool, _ extra: Any = "") {
    if !ok { failures += 1 }
    print(ok ? "✓" : "✗ FALLÓ", name, ok ? "" : extra)
}

final class World {
    let save = FakeNode("AXButton", "Nueva nota", action: "press")
    let trash = FakeNode("AXButton", "Eliminar", action: "press")
    let off = FakeNode("AXButton", "Apagado", action: "press", enabled: false)
    let note = FakeNode("AXTextArea", "Nota", value: "Hola", editable: true, multiline: true)
    let find = FakeNode("AXTextField", "Buscar", value: "viejo", editable: true)
    let pass = FakeNode("AXTextField", "Clave", value: "SECRETO", editable: true, secure: true)
    let foreign = FakeNode("AXButton", "Abrir archivo", pid: 99, action: "press")
    let row = FakeNode("AXRow", "Compras", action: "select")
    let item = FakeNode("AXMenuItem", "Nueva nota", action: "press")
    let d = FakeDesktop(), a = FakeApprover()
    var paused = false, time = Date(timeIntervalSince1970: 1_000_000), logs: [String] = []
    var e: Engine!
    init() {
        d.win = FakeNode("AXWindow", "Mis notas", [FakeNode("AXGroup", "", [save, trash, off, note, find, pass, foreign, row])])
        func menu(_ n: String, _ items: [FakeNode]) -> FakeNode { FakeNode("AXMenuBarItem", n, [FakeNode("AXMenu", "", items)]) }
        d.bar = FakeNode("AXMenuBar", "", [
            menu("Apple", [FakeNode("AXMenuItem", "Apagar equipo", action: "press")]),
            menu("Notas", [FakeNode("AXMenuItem", "Ajustes", action: "press")]),
            menu("Archivo", [item, FakeNode("AXMenuItem", "Compartir…", action: "press"),
                             FakeNode("AXMenuItem", "Gris", action: "press", enabled: false)]),
            menu("Servicios", [FakeNode("AXMenuItem", "Cualquiera", action: "press")]),
        ])
        d.pids = ["com.apple.Notes": 10]
        e = Engine(desktop: d, approver: a, now: { self.time }, log: { self.logs.append($0) }, autoPause: { self.paused = true })
        e.isPaused = { self.paused }
        e.settle = 0
    }
    func read(menus: Bool = false) -> String { e.handle(["cmd": "leer", "app": "notas", "menus": menus]).text }
    func id(_ name: String, menus: Bool = false) -> String {
        let line = read(menus: menus).split(separator: "\n").first { $0.hasPrefix("[") && $0.contains(name) } ?? "[nada]"
        return String(line.dropFirst().prefix { $0 != "]" })
    }
    func press(_ id: String, alive: () -> Bool = { true }) -> Reply { e.handle(["cmd": "pulsar", "id": id], alive: alive) }
    func write(_ id: String, _ t: String, _ replace: Bool = false) -> Reply {
        e.handle(["cmd": "escribir", "id": id, "texto": t, "reemplazar": replace])
    }
}

@main struct Tests {
    static func main() {
        // ---------- qué puede ver
        var w = World()
        let seen = w.read()
        check("lee sin preguntar", seen.contains("Mis notas") && seen.contains("Hola") && w.a.asks.isEmpty, seen)
        check("no muestra contraseñas", !seen.contains("SECRETO") && !seen.contains("Clave"), seen)
        check("no incluye controles de otros procesos ni apagados con número", !seen.contains("Abrir archivo") && !seen.contains("] botón \"Apagado"), seen)
        let menus = w.read(menus: true)
        check("menús: sin , ajustes, servicios, compartir ni apagados", menus.contains("Archivo > Nueva nota")
            && !["Apagar", "Ajustes", "Cualquiera", "Compartir", "Gris"].contains(where: menus.contains), menus)
        for app in ["Terminal", "com.apple.Terminal", "Ajustes del Sistema", "Trader Workstation", "Safari", "Notas2", "", "../Notas"] {
            for cmd in ["leer", "abrir"] {
                check("bloquea \(cmd) «\(app)»", !w.e.handle(["cmd": cmd, "app": app]).ok)
            }
        }
        check("y ni siquiera pregunta ni abre nada", w.a.asks.isEmpty && w.d.opened.isEmpty)
        check("reconoce nombres con mayúsculas o en inglés", findApp(" NOTES ") != nil && findApp("Text Edit") != nil)

        // ---------- cada acción pide permiso
        w = World()
        check("pulsar: pregunta, muestra app, control y ventana, y lo hace una vez", w.press(w.id("\"Nueva nota")).ok && w.save.activated == 1
            && w.a.asks == [Ask(app: "Notas", verb: "Pulsar", target: "botón «Nueva nota»", window: "Mis notas")], w.a.asks)
        check("cada acción vuelve a preguntar", w.press(w.id("\"Nueva nota")).ok && w.a.asks.count == 2 && w.save.activated == 2)
        _ = w.press(w.id("\"Eliminar"))
        check("marca lo delicado", w.a.asks.last!.risky)
        check("seleccionar una fila también pregunta", w.press(w.id("Compras")).ok && w.a.asks.last!.verb == "Seleccionar" && w.row.activated == 1)
        check("menú: pregunta y lo hace", w.press(w.id("Archivo > Nueva nota", menus: true)).ok && w.item.activated == 1 && w.a.asks.last!.target.contains("Archivo > Nueva nota"))
        check("escribir agrega al final y muestra el texto exacto", w.write(w.id("\"Nota\""), "\n- Leche ñ 🥛").ok && w.note.v == "Hola\n- Leche ñ 🥛"
            && w.a.asks.last!.text == "\n- Leche ñ 🥛" && w.a.asks.last!.old == nil, w.note.v)
        check("reemplazar un campo muestra lo anterior", w.write(w.id("\"Buscar"), "nuevo", true).ok && w.find.v == "nuevo" && w.a.asks.last!.old == "viejo" && w.a.asks.last!.risky)
        check("abrir una app también pregunta", w.e.handle(["cmd": "abrir", "app": "Calculadora"]).ok && w.a.asks.last!.verb == "Abrir" && w.d.opened == ["com.apple.calculator"])
        check("el registro no guarda textos, títulos ni nombres", !w.logs.joined().contains("Leche") && !w.logs.joined().contains("Mis notas")
            && !w.logs.joined().contains("Compras") && w.logs.count == 8, w.logs)

        w = World()
        w.a.answer = false
        _ = w.press(w.id("\"Nueva nota")); _ = w.write(w.id("\"Nota\""), "x")
        check("si dices que no, no hace nada", w.save.activated == 0 && w.note.v == "Hola" && !w.paused)
        _ = w.e.handle(["cmd": "abrir", "app": "TextEdit"])
        check("3 «No» seguidos → se pausa", w.paused && w.d.opened.isEmpty)
        let n = w.a.asks.count
        check("en pausa no lee, no actúa ni pregunta", !w.e.handle(["cmd": "leer", "app": "notas"]).ok && !w.press("s1.1").ok && w.a.asks.count == n)
        w = World()
        w.a.answer = false
        for _ in 0..<5 { _ = w.press(w.id("\"Nueva nota")); w.time += 100 }
        check("«No» separados por minutos no pausan", !w.paused)

        // ---------- cambios antes o durante el permiso
        let changes: [(String, (World) -> Void)] = [
            ("cambió el nombre del botón", { $0.save.i.label = "Eliminar todo" }),
            ("el botón se apagó", { $0.save.i.enabled = false }),
            ("el botón desapareció", { $0.save.alive = false }),
            ("se quitó de la ventana", { $0.d.win!.kids[0].kids.removeFirst() }),
            ("cambió el texto de la nota", { $0.note.v = "otra nota" }),
            ("cambió la selección", { $0.row.i.label = "Banco" }),
            ("cambió el título", { $0.d.win!.i.label = "Otra ventana" }),
            ("apareció un aviso", { $0.d.win!.kids.append(FakeNode("AXSheet", "¿Borrar?")) }),
            ("es otra ventana idéntica", { $0.d.win = FakeNode("AXWindow", "Mis notas", $0.d.win!.kids) }),
            ("la app se reinició", { $0.d.pids["com.apple.Notes"] = 11 }),
            ("la app se cerró", { $0.d.pids = [:] }),
            ("el control pasó a otro proceso", { $0.save.p = 99 }),
            ("se volvió un campo de contraseña", { $0.save.i.secure = true }),
            ("la Mac se bloqueó", { $0.d.locked = true }),
            ("le quitaste Accesibilidad", { $0.d.trusted = false }),
            ("pausaste el control", { $0.paused = true }),
            ("pasaron más de 2 minutos", { $0.time += 130 }),
        ]
        for (name, change) in changes {
            let before = World(), id1 = before.id("\"Nueva nota")
            change(before)
            let r1 = before.press(id1)
            let during = World(), id2 = during.id("\"Nueva nota")
            during.a.during = { change(during) }
            let r2 = during.press(id2)
            check("no actúa si \(name)", !r1.ok && before.save.activated == 0 && before.a.asks.isEmpty
                && !r2.ok && during.save.activated == 0 && during.a.asks.count == 1, (r1.text, before.a.asks.count, r2.text, during.save.activated))
        }
        w = World()
        var wid = w.id("\"Nota\"")
        w.a.during = { w.note.v = "nota distinta" }
        check("no escribe si cambiaste de nota mientras decidías", !w.write(wid, "x").ok && w.note.v == "nota distinta")
        w = World()
        wid = w.id("Archivo > Nueva nota", menus: true)
        w.a.during = { w.row.i.label = "Banco" }
        check("menú: no actúa si cambió la selección", !w.press(wid).ok && w.item.activated == 0)
        w = World()
        wid = w.id("Archivo > Nueva nota", menus: true)
        w.d.bar!.kids[2].kids[0].kids.removeFirst()
        check("menú: no actúa si ya no está en la barra", !w.press(wid).ok && w.item.activated == 0)
        w = World()
        var connected = true
        w.a.during = { connected = false }
        check("si Jarvis se desconecta, no se hace aunque la apruebes", !w.press(w.id("\"Nueva nota"), alive: { connected }).ok && w.save.activated == 0)

        // ---------- números y textos
        w = World()
        let old = w.id("\"Nueva nota")
        _ = w.read()
        check("un número de una lectura anterior no sirve", !w.press(old).ok && w.a.asks.isEmpty)
        let used = w.id("\"Nueva nota")
        _ = w.press(used)
        check("un número ya usado no se repite", !w.press(used).ok && w.save.activated == 1)
        for bad in ["", "1", "s", "s.1", "s1.", "x1.1", "s999999999999999999999.1", "s1.1.1", "-s1.1"] {
            check("rechaza el número «\(bad)»", !w.press(bad).ok)
        }
        w = World()
        for bad in ["", "a\u{200B}b", "a\u{202E}b", "a\u{0}b", "a\u{1B}[2Jb", "a\rb", "a\u{2028}b", "a\u{3164}b", String(repeating: "x", count: 2001)] {
            check("rechaza texto oculto, vacío o muy largo", !w.write(w.id("\"Nota\""), bad).ok)
        }
        check("no reemplaza notas completas", !w.write(w.id("\"Nota\""), "x", true).ok && w.note.v == "Hola")
        check("un campo de una línea no acepta saltos", !w.write(w.id("\"Buscar"), "a\nb").ok)
        check("no escribe en botones ni pulsa textos", !w.write(w.id("\"Nueva nota"), "x").ok && !w.press(w.id("\"Nota\"")).ok)
        check("…y nada de eso llegó a preguntar", w.a.asks.isEmpty)
        check("nombres con saltos o caracteres ocultos se muestran en una línea", oneLine("Guardar\n\n\u{202E}x\u{200B}y", 50) == "Guardar x y", oneLine("Guardar\n\n\u{202E}x\u{200B}y", 50))

        // ---------- fallas
        w = World()
        w.save.works = false
        let r = w.press(w.id("\"Nueva nota"))
        check("si macOS no confirma, lo dice y NO reintenta", w.save.activated == 1 && r.text.contains("no confirmó"))
        w = World()
        w.note.works = false
        check("si no puede comprobar el texto, lo dice", w.write(w.id("\"Nota\""), "x").text.contains("No pude confirmar"))
        w = World()
        w.d.win = FakeNode("AXWindow", "Enorme", (0..<500).map { FakeNode("AXButton", "B\($0)", action: "press") })
        let huge = w.id("\"B1\"")
        check("ventana demasiado grande: solo lectura", !w.press(huge).ok && w.a.asks.isEmpty && w.read().contains("solo puedo leerla"))
        w = World()
        w.d.win!.kids[0].p = 99
        check("ventana con contenido de otro proceso: no lo lee", !w.read().contains("Hola"))
        w = World()
        w.d.trusted = false
        check("sin Accesibilidad no lee, y lo explica", w.e.handle(["cmd": "leer", "app": "notas"]).text.contains("Accesibilidad") && w.e.handle(["cmd": "estado"]).text.contains("FALTA"))
        w = World()
        let wait = DispatchSemaphore(value: 0)
        var second = Reply(ok: true, text: "")
        let busyId = w.id("\"Nueva nota")
        w.a.during = {
            Thread { second = w.e.handle(["cmd": "leer", "app": "notas"]); wait.signal() }.start()
            wait.wait()
        }
        let first = w.press(busyId)
        check("con un permiso abierto, rechaza otras órdenes", first.ok && !second.ok && second.text.contains("ocupado") && w.a.asks.count == 1, (first.text, second.text))
        w = World()
        let late = w.id("\"Nueva nota")
        var checks = 0
        let lateReply = w.e.handle(["cmd": "pulsar", "id": late]) { checks += 1; return checks < 3 }
        check("si se cancela mientras se revisa la pantalla después del Sí, no actúa",
              !lateReply.ok && w.save.activated == 0 && w.a.asks.count == 1, lateReply.text)
        w = World()
        let latePause = w.id("\"Nueva nota")
        checks = 0
        let pausedReply = w.e.handle(["cmd": "pulsar", "id": latePause]) { checks += 1; if checks == 3 { w.paused = true }; return true }
        check("si pausas mientras se revisa la pantalla después del Sí, no actúa",
              !pausedReply.ok && w.save.activated == 0 && pausedReply.text.contains("PAUSA"), pausedReply.text)
        w = World()
        let logged = w.id("\"Nueva nota")
        w.a.during = { w.note.v = "SALDO PRIVADO" }
        _ = w.press(logged)
        check("si cambia después del Sí, el registro dice qué dato cambió, sin su contenido",
              w.logs.count == 1 && w.logs[0].contains("CANCELADA después del permiso | AXTextArea → AXTextArea: valor") && !w.logs[0].contains("SALDO") && !w.logs[0].contains("Hola"), w.logs)
        w = World()
        let logged2 = w.id("\"Nueva nota")
        w.note.i.label = "TITULO PRIVADO"
        w.note.i.role = "AX PRIVADO"
        _ = w.press(logged2)
        check("si cambia antes de preguntar, también queda en el registro, sin contenido",
              w.a.asks.isEmpty && w.logs.count == 1 && w.logs[0].contains("CANCELADA antes de preguntar") && !w.logs[0].contains("PRIVADO"), w.logs)
        w = World()
        let logged3 = w.id("\"Nueva nota")
        w.a.during = { w.paused = true }
        _ = w.press(logged3)
        check("si pausas con el permiso abierto, queda en el registro", w.logs.count == 1 && w.logs[0].contains("en pausa") && w.save.activated == 0, w.logs)
        // Lo que pasó con la Calculadora real: el botón verde de la ventana agregó un grupo
        func titled(_ subrole: String) -> (World, FakeNode) {
            let w = World(), green = FakeNode("AXButton", "", action: "press")
            green.i.subrole = subrole
            w.d.win!.kids += [green, FakeNode("AXButton", "Otro", action: "press")]
            return (w, green)
        }
        for subrole in windowButtons.sorted() {
            let (w1, b1) = titled(subrole), id1 = w1.id("\"Nueva nota")
            b1.kids = [FakeNode("AXGroup", "")]
            w1.a.during = { b1.kids = []; b1.i.enabled.toggle() }
            check("si cambia \(subrole) de la ventana, antes o después del Sí, pulsa lo aprobado",
                  w1.press(id1).ok && w1.save.activated == 1 && w1.a.asks.count == 1 && b1.activated == 0, w1.logs)
            check("  y \(subrole) no aparece en la lista", !titled(subrole).0.read().contains("sin nombre") && titled(subrole).0.read().components(separatedBy: "botón \"\"").count == 1)
        }
        let (w2, b2) = titled(""), id2b = w2.id("\"Nueva nota")
        b2.kids = [FakeNode("AXGroup", "DATO PRIVADO")]
        check("el mismo cambio en un botón de la app SÍ cancela, y el registro dice qué apareció, sin contenido",
              !w2.press(id2b).ok && w2.save.activated == 0 && w2.a.asks.isEmpty && w2.logs[0].contains("[+1 AXGroup]") && !w2.logs[0].contains("PRIVADO"), w2.logs)
        let (w3, b3) = titled("AXCloseButton")
        w3.d.win!.kids.removeAll { $0 === b3 }
        w3.d.win!.kids[0].kids.append(b3)
        let id3 = w3.id("\"Nueva nota")
        b3.kids = [FakeNode("AXGroup", "")]
        check("un botón con ese tipo, pero dentro de la app, se sigue revisando", !w3.press(id3).ok && w3.save.activated == 0, w3.logs)
        let (w4, _) = titled("AXFullScreenButton"), id4 = w4.id("\"Nueva nota")
        w4.d.win!.kids.append(FakeNode("AXSheet", "Aviso"))
        check("si aparece un aviso en la ventana, se sigue cancelando", !w4.press(id4).ok && w4.save.activated == 0, w4.logs)
        let (w5, _) = titled(""), id5 = w5.id("\"Nueva nota")
        w5.note.i.subrole = "SUBTIPO PRIVADO"
        check("el registro tampoco guarda subtipos raros", !w5.press(id5).ok && !w5.logs[0].contains("PRIVADO"), w5.logs)
        check("una orden desconocida no hace nada", !w.e.handle(["cmd": "teclas"]).ok && !w.e.handle([:]).ok)

        print("\nRESULTADO:", failures == 0 ? "todo bien" : "\(failures) fallas")
        exit(failures == 0 ? 0 : 1)
    }
}
