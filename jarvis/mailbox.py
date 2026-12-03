"""Lo común a todos los buzones (Gmail, Microsoft e IMAP como Hostinger).

Cada proveedor implementa Box. El resto de Jarvis (herramientas y avisos) no sabe de qué proveedor se trata.
Cada correo recibe un número corto y único ("c12") guardado en la base de datos junto con su cuenta: así una
respuesta nunca puede salir de la cuenta equivocada, aunque dos proveedores usen el mismo número interno.
"""
from __future__ import annotations

import os
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import formatdate, getaddresses, make_msgid
from html import unescape
from pathlib import Path

ADDRESS = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


class BoxDown(Exception):
    """El permiso o la contraseña ya no sirve: el usuario tiene que volver a conectar la cuenta."""


class MailNotFound(Exception):
    """El correo ya no existe (lo borraron o lo movieron)."""


class AccountError(Exception):
    """No se puede saber con certeza qué cuenta, correo o destinatario usar."""


@dataclass
class Mail:
    account: str
    rid: str  # identificador del proveedor
    sender: str = ""
    subject: str = ""
    date: str = ""
    snippet: str = ""
    ts: float = 0.0
    unread: bool = False
    bulk: bool = False  # promociones, redes sociales, listas
    link: str = ""
    to: str = ""
    cc: str = ""
    body: str = ""
    attachments: list[str] = field(default_factory=list)
    message_id: str = ""
    references: str = ""
    thread: str = ""


@dataclass
class Draft:
    to: list[str]
    body: str
    subject: str = ""
    cc: list[str] = field(default_factory=list)
    reply_to: Mail | None = None

    def final_subject(self) -> str:
        if self.subject or not self.reply_to:
            return self.subject
        original = self.reply_to.subject
        return original if original.lower().startswith("re:") else f"Re: {original}"


class Box:
    """Un buzón conectado."""

    kind = ""
    renew = ""  # comando para volver a conectar la cuenta

    def __init__(self, account: str) -> None:
        self.account = account

    async def search(self, query: str, limit: int) -> tuple[list[Mail], list[str]]:
        """(correos del más nuevo al más viejo, filtros que este proveedor no pudo aplicar)"""
        raise NotImplementedError

    async def get(self, rid: str) -> Mail:
        raise NotImplementedError

    async def changes(self, cursor: str | None, since: int, known: Callable[[str], bool]) -> tuple[list[Mail], str]:
        """Correos que llegaron a la bandeja desde cursor, y el cursor nuevo. Sin cursor: solo el punto de partida.
        since: hora (epoch) de la última revisión, por si el cursor ya no sirve. known: ya se avisó de ese correo."""
        raise NotImplementedError

    async def compose(self, draft: Draft, send: bool) -> str:
        """Envía (send=True) o guarda un borrador. Devuelve una nota para el usuario (normalmente vacía)."""
        raise NotImplementedError


# ------------------------------------------------------------------ cuentas conectadas
def boxes() -> list[Box]:
    """Todos los buzones conectados. El principal (el primer Gmail, si hay) va primero."""
    from .box_gmail import gmail_boxes
    from .box_imap import imap_boxes
    from .box_microsoft import microsoft_boxes

    out: dict[str, Box] = {}
    for box in [*gmail_boxes(), *microsoft_boxes(), *imap_boxes()]:
        out.setdefault(box.account, box)
    return list(out.values())


async def ready_boxes() -> list[Box]:
    from . import google

    try:
        await google.ready()  # migra la versión de una sola cuenta, si hace falta
    except Exception:  # noqa: BLE001 - un problema con Google no debe ocultar los demás buzones
        pass
    return boxes()


def already_connected(account: str, kind: str) -> str | None:
    """Si esa dirección ya está conectada con otro proveedor, dice cuál."""
    return next((b.kind for b in boxes() if b.account == account and b.kind != kind), None)


NO_BOXES = ("No hay ningún buzón conectado. Dile al usuario que conecte uno desde la terminal "
            "(las instrucciones están en el README, sección 'Buzones de correo').")


def resolve_box(cuenta: str = "") -> Box:
    """Convierte lo que diga el usuario ("escuela", "ventas@…") en un buzón; si es ambiguo, no adivina."""
    available = boxes()
    if not available:
        raise AccountError(NO_BOXES)
    wanted = (cuenta or "").strip().lower()
    if not wanted:
        return available[0]
    exact = [b for b in available if b.account == wanted]
    matches = exact or [b for b in available if wanted in b.account or wanted == b.kind.lower()]
    if len(matches) == 1:
        return matches[0]
    names = ", ".join(b.account for b in available)
    raise AccountError(f"No sé con certeza cuál es la cuenta '{cuenta}'. Cuentas conectadas: {names}.")


# ------------------------------------------------------------------ números cortos de los correos
ID_SCHEMA = """
CREATE TABLE IF NOT EXISTS mail_ids (
    id INTEGER PRIMARY KEY AUTOINCREMENT,    -- nunca se reutiliza
    account TEXT NOT NULL,
    rid TEXT NOT NULL,
    UNIQUE(account, rid)
);
"""


class MailIds:
    def __init__(self, store) -> None:
        self.store = store
        with store._lock:
            store.db.executescript(ID_SCHEMA)
            store.db.commit()

    def short(self, account: str, rid: str) -> str:
        with self.store._lock:
            self.store.db.execute("INSERT OR IGNORE INTO mail_ids(account, rid) VALUES (?,?)", (account, rid))
            row = self.store.db.execute("SELECT id FROM mail_ids WHERE account=? AND rid=?", (account, rid)).fetchone()
            self.store.db.commit()
        return f"c{row['id']}"

    def lookup(self, short: str) -> tuple[str, str]:
        m = re.fullmatch(r"c(\d{1,15})", str(short or "").strip().lower())
        row = None
        if m:
            with self.store._lock:
                row = self.store.db.execute("SELECT account, rid FROM mail_ids WHERE id=?", (int(m[1]),)).fetchone()
        if row is None:
            raise AccountError(f"No conozco el correo '{short}'. Búscalo con correo_buscar y usa su id (como c12).")
        return row["account"], row["rid"]


_ctx: dict = {}


def bind(store) -> None:
    _ctx["ids"] = MailIds(store)


def ids() -> MailIds:
    return _ctx["ids"]


# ------------------------------------------------------------------ archivos privados
def write_private(path: Path, text: str) -> None:
    """Guarda un archivo que solo puede leer tu usuario (nunca queda abierto a otros, ni un instante)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def valid_address(email: str) -> str:
    email = (email or "").strip().lower()
    if not ADDRESS.fullmatch(email):
        raise ValueError(f"'{email}' no parece una dirección de correo.")
    return email


# ------------------------------------------------------------------ texto y mensajes
def html_to_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|head).*?</\1>", " ", html)
    html = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", html)
    text = unescape(re.sub(r"<[^>]+>", " ", html))
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", text)).strip()


def recipients(*values: str) -> list[str]:
    """Direcciones válidas, sin repetir. Es exactamente lo que se muestra al pedir permiso y lo que se usa."""
    found = [a.strip() for _, a in getaddresses([v for v in values if v]) if a]
    return list(dict.fromkeys(a for a in found if ADDRESS.fullmatch(a)))


def build_message(account: str, draft: Draft) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = account
    msg["To"] = ", ".join(draft.to)
    if draft.cc:
        msg["Cc"] = ", ".join(draft.cc)
    msg["Subject"] = draft.final_subject()
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=account.rsplit("@", 1)[1])
    if draft.reply_to and draft.reply_to.message_id:
        msg["In-Reply-To"] = draft.reply_to.message_id
        msg["References"] = f"{draft.reply_to.references} {draft.reply_to.message_id}".strip()
    msg.set_content(draft.body)
    return msg


# ------------------------------------------------------------------ búsqueda (sintaxis de Gmail para todos)
def fold(text: str) -> str:
    """Minúsculas y sin acentos, para comparar."""
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


@dataclass
class Query:
    words: list[str] = field(default_factory=list)
    sender: list[str] = field(default_factory=list)
    to: list[str] = field(default_factory=list)
    subject: list[str] = field(default_factory=list)
    unread: bool | None = None
    attachment: bool = False
    after: float = 0.0
    before: float = 0.0
    ignored: list[str] = field(default_factory=list)

    def matches(self, m: Mail) -> bool:
        """Comprueba lo que se puede saber sin leer el cuerpo."""
        return (all(fold(v) in fold(m.sender) for v in self.sender)
                and all(fold(v) in fold(f"{m.to} {m.cc}") for v in self.to)
                and all(fold(v) in fold(m.subject) for v in self.subject)
                and (self.unread is None or m.unread == self.unread)
                and (not self.after or m.ts >= self.after) and (not self.before or m.ts < self.before))


def parse_query(text: str) -> Query:
    """Entiende lo más usado de la sintaxis de Gmail; lo demás lo reporta en 'ignored' (no lo inventa)."""
    q = Query()
    for neg, key, value, quoted, word in re.findall(r'(-?)(\w+):("[^"]*"|\S+)|"([^"]+)"|(\S+)', text or ""):
        raw = f"{neg}{key}:{value}" if key else quoted or word
        key, value = key.lower(), value.strip('"()')
        if not key:
            if quoted:
                q.words.append(quoted)
            elif word in ("OR", "AND", "|", "{", "}", "(", ")") or word.startswith("-"):
                q.ignored.append(word)
            else:
                q.words.append(word.strip("(){}"))
        elif neg:
            q.ignored.append(raw)
        elif (key, value.lower()) in (("in", "inbox"), ("category", "primary"), ("label", "inbox")):
            continue
        elif key == "is" and value.lower() in ("unread", "read"):
            q.unread = value.lower() == "unread"
        elif key == "has" and value.lower() == "attachment":
            q.attachment = True
        elif key in ("from", "to", "subject") and value:
            {"from": q.sender, "to": q.to, "subject": q.subject}[key].append(value)
        elif key in ("newer_than", "older_than") and (m := re.fullmatch(r"(\d{1,4})([hdmy])", value.lower())):
            hours = {"h": 1, "d": 24, "m": 24 * 30, "y": 24 * 365}[m[2]] * int(m[1])
            when = (datetime.now() - timedelta(hours=hours)).timestamp()
            if key == "newer_than":
                q.after = max(q.after, when)
            else:
                q.before = when
        elif key in ("after", "before") and (m := re.fullmatch(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", value)):
            try:
                when = datetime(int(m[1]), int(m[2]), int(m[3])).timestamp()
            except ValueError:
                q.ignored.append(raw)
                continue
            if key == "after":
                q.after = max(q.after, when)
            else:
                q.before = when
        else:
            q.ignored.append(raw)
    q.words = [w for w in q.words if w]
    return q
