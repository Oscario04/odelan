"""Apps de la Mac, a través de Jarvis Control (carpeta control/).

Aquí no hay ningún permiso de macOS: solo se le mandan peticiones a esa app. Ella decide qué apps se pueden usar y
pide tu "Sí" en su propia ventana para CADA acción. Por eso estas herramientas son "safe" aquí: si también pidieran
permiso en Jarvis, tendrías que aprobar dos veces.
"""
from __future__ import annotations

import asyncio
import json
import re
import unicodedata

from .config import ROOT
from .tools import UNTRUSTED, tool

SOCKET = ROOT / "data" / "control.sock"
TIMEOUT_S = 85  # la ventana de permiso espera 60 s
CLOSED = ("Jarvis Control no está abierta. Pídele al usuario que la abra (está en Aplicaciones, dentro de su carpeta "
          "personal). No intentes otra vía.")


async def _send(**request) -> str:
    writer = None
    try:
        async with asyncio.timeout(TIMEOUT_S):
            reader, writer = await asyncio.open_unix_connection(str(SOCKET), limit=1_000_000)
            writer.write(json.dumps(request, ensure_ascii=False).encode() + b"\n")
            await writer.drain()
            line = await reader.readline()
        reply = json.loads(line)
        text = str(reply["text"])
        return UNTRUSTED + text if reply.get("ok") else text
    except (FileNotFoundError, ConnectionRefusedError):
        return CLOSED
    except TimeoutError:
        return "Jarvis Control no respondió a tiempo. La acción pudo haberse hecho: lee la app antes de repetirla."
    except (OSError, ValueError, KeyError, TypeError):
        return "Se cortó la conexión con Jarvis Control. La acción pudo haberse hecho: lee la app antes de repetirla."
    finally:
        if writer:
            writer.close()  # si la petición se canceló, Jarvis Control lo nota y ya no actúa


# ------------------------------------------------------------------ qué pasó de verdad
# El modelo puede decir "ya lo hice" aunque no sea cierto: esto se decide con la respuesta de Jarvis Control.
ACTIONS = {"mac_abrir": "abrir", "mac_pulsar": "pulsar", "mac_escribir": "escribir"}


UNSURE = "No se pudo confirmar. La acción pudo haberse hecho: revisa la app antes de repetirla."


def problem(name: str, result: str) -> str | None:
    """None = Jarvis Control confirmó la acción (o la lectura). Si no, el motivo, que nunca trae contenido de la app."""
    if result.startswith("Error"):  # podría repetir texto inventado por el modelo
        return "La petición venía mal formada, así que no se hizo nada."
    line = result.removeprefix(UNTRUSTED).split("\n", 1)[0]
    if not result.startswith(UNTRUSTED):
        return line
    done = line.startswith("Hecho: ") or line == "Texto escrito y comprobado." or line.endswith(" está abierta.")
    # Con contenido de la app no se repite nada de la respuesta: se usa un texto fijo.
    return None if done or name not in ACTIONS else UNSURE


FAILED = "La última acción no quedó confirmada."
CHECKED = "Comprobado:"
DID = f"{CHECKED} Jarvis Control hizo"
NOT_DONE = "No se hizo la acción que pediste."
ASK_OPEN = "¿Quieres que la abra?"
REFUSED = "No lo hice porque no lo autorizaste."  # respuesta del código al recibir un "no"


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


# ------------------------------------------------------------------ ¿el usuario pidió una acción?
_APP = re.compile(r"\b(calculadora|textedit|app (de )?notas)\b|\b(en|abre|abreme|abrir) (la app (de )?)?notas\b(?! (de|del|para|sobre)\b)")
_ASKS = r"(?:puedes|podrias|favor de|ayudame a|quiero|necesito|vuelve(?:lo|la)? a)"
_IT = r"(?:me)?(?:l[oae]s?)?"


def _verbs(imperative: str, infinitive: str) -> re.Pattern:
    return re.compile(rf"\b(?:(?:{imperative}){_IT}|{_ASKS} (?:{infinitive}){_IT})\b")


# Estos verbos casi siempre son para un control; los otros solo cuentan si se nombra la app ("escribe un poema" no).
_PRESS = _verbs("presiona|pulsa|oprime|aprieta|teclea|haz(?:le)? clic|da(?:le)? clic", "presionar|pulsar|oprimir|apretar|teclear|hacer(?:le)? clic|dar(?:le)? clic")
_WRITE = _verbs("escribe|agrega|anade|anota|pon|reemplaza|selecciona|crea", "escribir|agregar|anadir|anotar|poner|reemplazar|seleccionar|crear")
_OPEN = re.compile(rf"\b(?:abre(?:me)?|{_ASKS} abrir(?:me)?) (?:la |el )?(?:app )?(?:de )?(?:calculadora|textedit|notas)\b(?! (?:de|del|para|sobre)\b)")
_NEGATED = re.compile(r"\b(no|sin|nunca|tampoco)( \w+){0,2} ?$")
_NOT_ORDER = re.compile(r"\s*(y )?(que|como|cuando|por que|cual|quien|donde|cuanto|si)\b")
_WEB = re.compile(r"\b(pagina|chrome|navegador|enlace|link|sitio|web)\b|https?:")
_YES = re.compile(r"\s*(si|claro|dale|va|ok|okay|sale|adelante|por favor|abrela|hazlo)\b")


def wanted(text: str, used_mac: bool, last_answer: str = "") -> tuple[str, bool]:
    """Qué acción pidió el usuario en una app: "usar" (pulsar o escribir), "abrir" o "" (ninguna clara).
    El segundo dato dice si es inequívoca (pulsar algo en una app que nombró)."""
    plain = _plain(text)
    if last_answer.rstrip().endswith(ASK_OPEN) and _YES.match(plain):
        return "abrir", True
    if re.search(r"\b(solo|solamente|unicamente) (lee|leer|leela)\b", plain):
        return "", False
    named = bool(_APP.search(plain))
    found = {"press": False, "write": False, "open": False}
    for sentence in re.split(r"[.?!¿¡;,\n]+", plain):
        if _NOT_ORDER.match(sentence):
            continue
        for kind, verbs in (("press", _PRESS), ("write", _WRITE), ("open", _OPEN)):
            found[kind] |= any(not _NEGATED.search(sentence[:m.start()]) for m in verbs.finditer(sentence))
    if found["press"] and (named or (used_mac and not _WEB.search(plain))):
        return "usar", named
    if found["write"] and named:
        return "usar", False
    return ("abrir", False) if found["open"] else ("", False)


# Herramientas que no hacen lo que se pidió: usarlas no justifica decir "ya lo hice".
_PASSIVE = {"fecha_hora", "buscar_conocimiento", "guardar_conocimiento", "recordar_dato", "proyecto_info", "proyecto_nota"}


def pending(want: tuple[str, bool], done: list[str], ran: dict[str, bool]) -> bool:
    """¿Falta la acción pedida? ran = herramientas usadas en este turno y si funcionaron."""
    kind, explicit = want
    if not kind:
        return False
    if not explicit and any(not n.startswith("mac_") and n not in _PASSIVE for n in ran):
        return False  # lo hizo de otra forma (p. ej. en el navegador o en un archivo)
    if kind == "abrir":
        return not done and not (ran.get("mac_leer") and not explicit)  # si la pudo leer, ya estaba abierta
    return not {"pulsar", "escribir"} & set(done)


NUDGE = ("[AVISO DEL SISTEMA, no es un mensaje del usuario] En este turno todavía NO se ha hecho la acción que pidió el "
         "usuario. Lo de turnos anteriores no cuenta. Usa mac_leer y después la herramienta de la acción, con un id de esa "
         "lectura. Si el control exacto no existe, no uses otro. No digas que ya se hizo.")


def not_done(done: list[str], read_problem: str | None, app: str) -> str:
    """Respuesta escrita por el código cuando no se hizo la acción pedida."""
    before = f"Sí se confirmó: {', '.join(done)}. " if done else ""
    if read_problem and NOT_OPEN in read_problem:
        return f"{before}{app} está cerrada, así que no hice la acción. {ASK_OPEN}"
    why = read_problem or "Odelan no llegó a pedirla. Puede que no encontrara el control; intenta pedirla otra vez."
    return f"{before}{NOT_DONE} {why}"


# ------------------------------------------------------------------ qué ve el modelo de turnos anteriores
_AGAIN = "El estado pudo cambiar: si lo piden otra vez, hay que usar mac_leer y volver a hacerlo.)"


def for_model(history: list[dict]) -> list[dict]:
    """Historial sin datos viejos de las apps. El modelo los copiaba como si fueran el estado actual: avisos ("falta
    Accesibilidad"), resultados ("ya presioné el 7") e ids caducados. Así ya no usaba la herramienta.
    El usuario sí sigue viendo todo completo."""
    out: list[dict] = []
    user, acted, used_mac = "", False, False
    dropped: set[str] = set()
    for m in history:
        role, text = m.get("role"), m.get("content") or ""
        if role == "user":
            user, acted = text, False
        elif role == "tool" and m.get("tool_call_id") in dropped:
            continue
        elif role == "assistant" and m.get("tool_calls"):
            names = [c["function"]["name"] for c in m["tool_calls"]]
            acted |= any(n in ACTIONS for n in names)
            keep = [c for c in m["tool_calls"] if not c["function"]["name"].startswith("mac_")]
            if len(keep) < len(names):
                used_mac = True
                dropped |= {c["id"] for c in m["tool_calls"]} - {c["id"] for c in keep}
                if not keep:
                    continue
                m = {**m, "content": "", "tool_calls": keep}
        elif role == "assistant":
            if REFUSED in text:  # el modelo copiaba "no lo autorizaste" en vez de volver a pedir permiso
                text = f"{text.split(REFUSED)[0]}(El usuario no lo autorizó en ese momento. Si lo vuelve a pedir, usa la herramienta y se le preguntará de nuevo.)"
            elif FAILED in text:
                text = f"{text.split(FAILED)[0]}(Ese intento falló. {_AGAIN}"
            elif NOT_DONE in text:
                text = f"{text.split(NOT_DONE)[0]}(Esa acción no se hizo. {_AGAIN}"
            elif DID in text:
                text = f"(Esa acción ya terminó. {_AGAIN}"
            elif not text.rstrip().endswith(ASK_OPEN) and (acted or (CHECKED in text and wanted(user, used_mac)[0])):
                text = f"(Esa acción no quedó comprobada. {_AGAIN}"
            m = {**m, "content": text.split(CHECKED)[0].strip()}
        out.append(m)
    return out


def app_in(raw_args: str | None) -> str:
    try:
        app = json.loads(raw_args or "{}").get("app")
    except (ValueError, AttributeError):
        app = None
    return app if app in ("Notas", "Calculadora", "TextEdit") else "La app"


def about_mac(text: str) -> bool:
    return any(w in text.lower() for w in ("calculadora", "textedit", "notas"))


NOT_OPEN = ("está cerrada. Si el usuario pidió abrirla o hacer algo en ella, usa mac_abrir. Si solo pidió leerla o "
            "dijo que no la abrieras, NO la abras: dile que está cerrada.")


APP = {"type": "string", "enum": ["Notas", "Calculadora", "TextEdit"]}
ID = {"type": "string", "description": "Como s412.3, de la última lectura."}


@tool(
    "mac_leer",
    "Lee la ventana de una app de la Mac (o sus menús) y da el id de cada control.",
    {"app": APP, "menus": {"type": "boolean"}},
    ["app"],
    summary=lambda a: f"Leer {str(a.get('app', ''))[:40]} en la Mac",
)
async def mac_leer(app: str, menus: bool = False) -> str:
    text = await _send(cmd="leer", app=str(app), menus=menus is True)
    # Que esté cerrada no significa que el usuario quiera abrirla (la app sugiere mac_abrir y el modelo le hacía caso).
    return text.replace("no está abierta. Usa mac_abrir.", NOT_OPEN) if not text.startswith(UNTRUSTED) else text


@tool(
    "mac_abrir",
    "Abre una app de la Mac.",
    {"app": APP},
    ["app"],
    summary=lambda a: f"Abrir {str(a.get('app', ''))[:40]} (autorízalo en la ventana de Jarvis Control)",
)
async def mac_abrir(app: str) -> str:
    return await _send(cmd="abrir", app=str(app))


@tool(
    "mac_pulsar",
    "Pulsa o selecciona UN control. Devuelve la ventana actualizada con ids nuevos.",
    {"id": ID},
    ["id"],
    summary=lambda a: "Pulsar un control en la Mac (autorízalo en la ventana de Jarvis Control)",
)
async def mac_pulsar(id: str) -> str:  # noqa: A002
    return await _send(cmd="pulsar", id=str(id))


@tool(
    "mac_escribir",
    "Agrega texto al final de un campo, nota o documento. 'reemplazar' solo sirve en campos de una línea.",
    {"id": ID, "texto": {"type": "string"}, "reemplazar": {"type": "boolean"}},
    ["id", "texto"],
    summary=lambda a: "Escribir en la Mac (revisa el texto en la ventana de Jarvis Control)",
)
async def mac_escribir(id: str, texto: str, reemplazar: bool = False) -> str:  # noqa: A002
    return await _send(cmd="escribir", id=str(id), texto=str(texto), reemplazar=reemplazar is True)
