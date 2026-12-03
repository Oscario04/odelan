"""Proyectos del usuario: Jarvis los reconoce por nombre o alias ("ruta café") sin que se los expliquen.

- Las fichas viven en data/proyectos.md (Markdown, una sección "## Nombre" por proyecto). Puedes editarlas a mano.
- Un índice corto (nombre + alias + una línea) va SIEMPRE en las instrucciones de Jarvis.
- Las fichas completas se cargan en la base de conocimiento (kind="proyecto") y con la herramienta proyecto_info.
- proyecto_nota agrega avances que el usuario le cuente, con fecha, a la ficha correspondiente.
"""
from __future__ import annotations

import difflib
import hashlib
import re
import unicodedata
from datetime import datetime

from .config import settings
from .tools import tool

PROJECTS_FILE = settings.data_dir / "proyectos.md"
_HASH_FILE = settings.data_dir / "proyectos.hash"
_ctx: dict = {}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in s if not unicodedata.combining(c)))


def load_cards() -> list[dict]:
    if not PROJECTS_FILE.exists():
        return []
    text = PROJECTS_FILE.read_text()
    cards = []
    for block in re.split(r"(?m)^## ", text)[1:]:
        name, _, body = block.partition("\n")
        name = name.strip()
        if not name or name.lower().startswith(("otros temas", "relación", "relacion")):
            if name:
                cards.append({"name": name, "aliases": [], "summary": "", "text": f"## {block.strip()}", "misc": True})
            continue
        alias_m = re.search(r"\*\*Alias\*\*[^:]*:\s*(.+)", body)
        aliases = [a.strip(" .\"'`") for a in re.split(r"[,;/]| o ", alias_m.group(1))] if alias_m else []
        what_m = re.search(r"\*\*Qué es:\*\*\s*(.+)", body)
        summary = what_m.group(1).strip() if what_m else ""
        summary = re.split(r"(?<=[.:])\s", summary)[0][:110]
        cards.append({"name": name, "aliases": [a for a in aliases if a][:8], "summary": summary,
                      "text": f"## {block.strip()}", "misc": False})
    return cards


def index_text() -> str:
    """Índice compacto (nombre y de qué trata) para las instrucciones de Jarvis (estable mientras no cambie el archivo)."""
    cards = [c for c in load_cards() if not c["misc"]]
    if not cards:
        return "(todavía no hay proyectos registrados)"
    lines = []
    for c in cards:
        short = c["summary"] if len(c["summary"]) <= 60 else c["summary"][:60].rsplit(" ", 1)[0] + "…"
        lines.append(f"- {c['name']}: {short}")
    return "\n".join(lines)


def find_all(nombre: str) -> list[dict]:
    """Proyectos que coinciden con el nombre/alias. Si hay varios igual de buenos (p. ej. "ruta café" para
    la API, la app y la web), devuelve todos."""
    q = _norm(nombre)
    if not q:
        return []
    scored = []
    for c in load_cards():
        if c["misc"]:
            continue
        best = 0
        for cand in [c["name"], *c["aliases"]]:
            n = _norm(cand)
            if n:
                best = max(best, 3 if n == q else 2 if (q in n or n in q) else 0)
        if best:
            scored.append((best, c))
    if not scored:
        # Tolerancia a errores de dictado ("quantum camins" → "quantum kmeans", "tecuba" → "tekuva")
        for c in load_cards():
            if c["misc"]:
                continue
            ratio = max((difflib.SequenceMatcher(None, q, _norm(a)).ratio() for a in [c["name"], *c["aliases"]]
                         if _norm(a)), default=0)
            if ratio >= 0.72:
                scored.append((ratio, c))
        if not scored:
            return []
    top = max(s for s, _ in scored)
    return [c for s, c in scored if s == top]


def mentioned(text: str, max_chars: int = 7000) -> list[dict]:
    """Proyectos que el usuario menciona en su mensaje (por nombre o alias), para pegar su ficha automáticamente."""
    t = _norm(text)
    if not t:
        return []
    hits = []
    for c in load_cards():
        if c["misc"] or c["name"].lower().startswith("jarvis"):
            continue  # "Hey Jarvis" no debe traer la ficha del propio Jarvis
        for cand in [c["name"].split("(")[0], *c["aliases"]]:
            n = _norm(cand)
            if len(n) >= 4 and n in t:
                hits.append(c)
                break
            generic = re.match(r"(?i)\s*(proyecto|el |la |los |las |mi |mis |app |tarea|curso)", cand)
            if len(n) >= 9 and not generic and any(  # nombre largo dictado con errores ("quantumcamins")
                difflib.SequenceMatcher(None, n, t[i:i + len(n)]).ratio() >= 0.8
                for i in range(0, max(1, len(t) - len(n) + 1))
            ):
                hits.append(c)
                break
    out, total = [], 0
    for c in hits:
        if total + len(c["text"]) > max_chars:
            break
        out.append(c)
        total += len(c["text"])
    return out


def _sections(text: str, keep: tuple[str, ...] = (), drop: tuple[str, ...] = ()) -> str:
    """Filtra las viñetas principales de una ficha ("- **Qué es:** …") por su título."""
    head, *parts = re.split(r"(?m)^(?=- \*\*)", text)
    title = lambda p: re.sub(r"[*:]", "", p[2:].split("\n")[0]).strip().lower()  # noqa: E731
    if keep:
        parts = [p for p in parts if title(p).startswith(keep)]
    parts = [p for p in parts if not (drop and title(p).startswith(drop))]
    return (head + "".join(parts)).strip()


def for_context(text: str) -> list[dict]:
    """Fichas para pegar en la pregunta. Un proyecto: ficha completa (sin los alias). Varios (p. ej. las 4
    partes de Ruta Café): resumen de cada uno, para que entren todos sin retrasar la respuesta."""
    cards = mentioned(text, max_chars=40000)
    if len(cards) == 1:
        c = cards[0]
        return [{"name": c["name"], "text": _sections(c["text"], drop=("alias",)), "full": True}]
    brief = ("qué es", "estado", "pendientes", "notas de jarvis") if len(cards) == 2 else \
            ("qué es", "pendientes", "notas de jarvis")
    out, total = [], 0
    for c in cards:
        short = _sections(c["text"], keep=brief)
        if total + len(short) > 6000:
            break
        out.append({"name": c["name"], "text": short, "full": False})
        total += len(short)
    return out


def find(nombre: str) -> dict | None:
    matches = find_all(nombre)
    return matches[0] if len(matches) == 1 else None


async def sync_knowledge(store) -> int:
    """Si el archivo de proyectos cambió, recarga las fichas en la base de conocimiento."""
    if not PROJECTS_FILE.exists():
        return 0
    digest = hashlib.sha256(PROJECTS_FILE.read_bytes()).hexdigest()
    if _HASH_FILE.exists() and _HASH_FILE.read_text() == digest:
        return 0
    store.delete_kind("proyecto")
    n = 0
    for c in load_cards():
        n += await store.add_knowledge(c["text"], source=f"proyecto:{c['name']}", title=c["name"], kind="proyecto")
    _HASH_FILE.write_text(digest)
    return n


def vocabulary(max_chars: int = 300) -> str:
    """Nombres de proyectos para que Whisper los escriba bien al dictar."""
    names = []
    for c in load_cards():
        if not c["misc"]:
            base = c["name"].split("(")[0].strip()
            if base not in names:
                names.append(base)
    return ", ".join(names)[:max_chars]


def bind(store) -> None:
    _ctx["store"] = store


@tool(
    "proyecto_info",
    "Devuelve la ficha completa de uno de los proyectos del usuario (qué es, tecnologías, dónde está, estado, "
    "pendientes). Úsala cuando mencione un proyecto aunque sea por un nombre corto o un apodo.",
    {"nombre": {"type": "string", "description": "Nombre o apodo del proyecto, p. ej. 'ruta café'."}},
    ["nombre"],
)
async def proyecto_info(nombre: str) -> str:
    matches = find_all(nombre)
    if matches:
        return "\n\n".join(c["text"] for c in matches[:5])
    cards = [x for x in load_cards() if not x["misc"]]
    best = max(cards, key=lambda c: max(difflib.SequenceMatcher(None, _norm(nombre), _norm(a)).ratio()
                                        for a in [c["name"], *c["aliases"]] if _norm(a)), default=None)
    names = ", ".join(x["name"] for x in cards)
    hint = f" ¿Quizá se refiere a «{best['name']}»? Pregúntaselo." if best else ""
    return (f"No encontré un proyecto llamado '{nombre}' (puede ser un error de dictado).{hint} "
            f"Proyectos registrados: {names or '(ninguno)'}. No inventes un proyecto.")


@tool(
    "proyecto_nota",
    "Anota en la ficha de un proyecto un avance, decisión o pendiente que el usuario te cuente "
    "(p. ej. 'ya terminé el login de Ruta Café'). Así la próxima vez lo sabrás.",
    {"nombre": {"type": "string"}, "nota": {"type": "string"}},
    ["nombre", "nota"],
)
async def proyecto_nota(nombre: str, nota: str) -> str:
    matches = find_all(nombre)
    if len(matches) > 1:
        return ("Hay varios proyectos con ese nombre: " + ", ".join(m["name"] for m in matches)
                + ". Usa el nombre exacto del que corresponde (o pregunta al usuario).")
    c = matches[0] if matches else None
    if not c:
        return f"No encontré el proyecto '{nombre}'. Pregunta al usuario cuál es."
    text = PROJECTS_FILE.read_text()
    header = f"## {c['name']}\n"
    start = text.index(header)
    nxt = text.find("\n## ", start + len(header))
    end = len(text) if nxt == -1 else nxt
    section = text[start:end].rstrip("\n")
    line = f"  - {datetime.now():%Y-%m-%d}: {nota.strip()}"
    if "**Notas de Jarvis:**" in section:
        section += "\n" + line
    else:
        section += "\n- **Notas de Jarvis:**\n" + line
    rest = ("\n" + text[end:].lstrip("\n")) if nxt != -1 else ""
    PROJECTS_FILE.write_text(text[:start] + section + "\n" + rest)
    if "store" in _ctx:
        await sync_knowledge(_ctx["store"])
    return f"Anotado en {c['name']}: {nota.strip()}"
