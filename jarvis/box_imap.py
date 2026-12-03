"""Buzones IMAP/SMTP, como los de tu dominio en Hostinger.

Conectar un buzón:  uv run jarvis-imap
La contraseña la escribes tú en la terminal (no se ve) y se guarda en el Llavero de macOS, nunca en un archivo.
Los servidores se guardan en data/imap_accounts/. Siempre se usa conexión cifrada con certificado verificado.
"""
from __future__ import annotations

import asyncio
import base64
import email
import email.policy
import getpass
import imaplib
import json
import re
import shlex
import smtplib
import ssl
import subprocess
import threading
import time
from datetime import datetime
from email.message import EmailMessage
from email.utils import parsedate_to_datetime

from .config import settings
from .mailbox import (Box, BoxDown, Draft, Mail, MailNotFound, Query, already_connected, build_message, html_to_text,
                      parse_query, valid_address, write_private)

ACCOUNTS_DIR = settings.data_dir / "imap_accounts"
KEYCHAIN_SERVICE = "jarvis-correo"
HOSTINGER = {"imap": "imap.hostinger.com", "imap_port": 993, "smtp": "smtp.hostinger.com", "smtp_port": 465}
TIMEOUT = 30
HEAD_BYTES = 40_000  # para avisos y listas basta el inicio de cada correo
FULL_BYTES = 5_000_000
HOST = re.compile(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


# ------------------------------------------------------------------ contraseña en el Llavero de macOS
def save_password(account: str, password: str) -> None:
    """Se manda por la entrada estándar de 'security': así nunca aparece en la lista de procesos."""
    secret = "b64:" + base64.b64encode(password.encode()).decode()
    command = (f"add-generic-password -U -a {shlex.quote(account)} -s {KEYCHAIN_SERVICE} "
               f"-l {shlex.quote('Jarvis: correo ' + account)} -w {secret}\n")
    subprocess.run(["/usr/bin/security", "-i"], input=command, text=True, capture_output=True, timeout=30, check=False)
    if load_password(account) != password:
        raise RuntimeError("No pude guardar la contraseña en el Llavero de macOS.")


def load_password(account: str) -> str | None:
    r = subprocess.run(["/usr/bin/security", "find-generic-password", "-a", account, "-s", KEYCHAIN_SERVICE, "-w"],
                       capture_output=True, text=True, timeout=30, check=False)
    value = r.stdout.strip()
    if r.returncode != 0 or not value.startswith("b64:"):
        return None
    return base64.b64decode(value[4:]).decode()


def delete_password(account: str) -> None:
    subprocess.run(["/usr/bin/security", "delete-generic-password", "-a", account, "-s", KEYCHAIN_SERVICE],
                   capture_output=True, timeout=30, check=False)


# ------------------------------------------------------------------ conexiones
def open_imap(cfg: dict, account: str, password: str) -> imaplib.IMAP4_SSL:
    conn = imaplib.IMAP4_SSL(cfg["imap"], cfg["imap_port"], ssl_context=ssl.create_default_context(), timeout=TIMEOUT)
    try:
        conn.login(account, password)
    except imaplib.IMAP4.abort:  # el servidor cortó la conexión: no es un problema de contraseña
        raise
    except imaplib.IMAP4.error as e:
        try:
            conn.shutdown()
        except OSError:
            pass
        text = str(e).lower()
        if any(k in text for k in ("unavailable", "try again", "too many", "limit", "temporar", "inuse")):
            raise RuntimeError("El servidor de correo no está disponible por ahora.") from e
        raise BoxDown(f"El servidor rechazó la contraseña de {account}.") from e
    return conn


def open_smtp(cfg: dict, account: str, password: str) -> smtplib.SMTP:
    context = ssl.create_default_context()
    if cfg["smtp_port"] == 465:
        conn = smtplib.SMTP_SSL(cfg["smtp"], 465, context=context, timeout=TIMEOUT)
    else:
        conn = smtplib.SMTP(cfg["smtp"], cfg["smtp_port"], timeout=TIMEOUT)
        conn.starttls(context=context)  # si no hay cifrado, falla: nunca se manda la contraseña sin cifrar
    try:
        conn.login(account, password)
    except smtplib.SMTPAuthenticationError as e:
        conn.close()
        raise BoxDown(f"El servidor de envío rechazó la contraseña de {account}.") from e
    return conn


def imap_boxes() -> list[Box]:
    if not ACCOUNTS_DIR.exists():
        return []
    return [_box(f.stem) for f in sorted(ACCOUNTS_DIR.glob("*@*.json"))]


_cache: dict[str, "ImapBox"] = {}


def _box(account: str) -> "ImapBox":
    """Una sola instancia por cuenta: reutiliza la conexión en lugar de iniciar sesión cada minuto."""
    stamp = (ACCOUNTS_DIR / f"{account}.json").stat().st_mtime_ns
    box = _cache.get(account)
    if box is None or box.stamp != stamp:  # nueva, o se volvió a conectar con jarvis-imap
        box = _cache[account] = ImapBox(account, json.loads((ACCOUNTS_DIR / f"{account}.json").read_text()), stamp)
    return box


def _quoted(value: str) -> str:
    """Texto seguro para una búsqueda IMAP. Muchos servidores no aceptan acentos: se busca la parte sin ellos."""
    best = max(re.findall(r"[\x20-\x7e]+", value) or [""], key=len).strip()
    return '"' + best.replace("\\", "\\\\").replace('"', '\\"') + '"' if len(best) >= 2 else ""


class ImapBox(Box):
    kind = "IMAP"
    renew = "uv run jarvis-imap"

    def __init__(self, account: str, cfg: dict, stamp: int = 0) -> None:
        super().__init__(account)
        self.cfg, self.stamp = cfg, stamp
        self.kind = "Hostinger" if cfg["imap"].endswith(".hostinger.com") else "IMAP"
        self._lock = threading.Lock()
        self._conn: imaplib.IMAP4_SSL | None = None

    # ------------------------------------------------------------ conexión
    def _password(self) -> str:
        password = load_password(self.account)
        if password is None:
            raise BoxDown(f"No encontré la contraseña de {self.account} en el Llavero de macOS.")
        return password

    def _drop(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.shutdown()
            except (OSError, imaplib.IMAP4.error):
                pass

    def _run(self, fn, retry: bool = True):
        """Ejecuta fn(conexión). Si la conexión se cayó (la Mac durmió), la abre otra vez y reintenta.
        retry=False para acciones que no deben repetirse (guardar un correo)."""
        with self._lock:
            for attempt in (1, 2):
                reused = self._conn is not None
                try:
                    if self._conn is None:
                        self._conn = open_imap(self.cfg, self.account, self._password())
                    if reused and not retry:
                        self._conn.noop()  # comprobar que sigue viva antes de una acción que no se repite
                except (imaplib.IMAP4.abort, OSError):
                    self._drop()
                    if attempt == 2 or not reused:
                        raise
                    continue
                try:
                    return fn(self._conn)
                except (imaplib.IMAP4.abort, OSError):
                    self._drop()
                    if attempt == 2 or not reused or not retry:
                        raise
                except Exception:
                    self._drop()  # estado incierto: la próxima vez se empieza limpio
                    raise
        raise RuntimeError("No pude conectarme al buzón.")

    @staticmethod
    def _ok(result) -> list:
        status, data = result
        if status != "OK":
            raise RuntimeError("El servidor de correo no pudo completar la operación.")
        return data

    def _open_inbox(self, conn) -> int:
        """Abre la bandeja en SOLO LECTURA (no marca nada como leído) y devuelve su UIDVALIDITY."""
        self._ok(conn.select("INBOX", readonly=True))
        value = conn.response("UIDVALIDITY")[1]
        return int(value[-1]) if value and value[-1] else 0

    # ------------------------------------------------------------ leer
    def _parse(self, meta: str, raw: bytes, validity: int) -> Mail:
        msg = email.message_from_bytes(raw, policy=email.policy.default)

        def header(name: str) -> str:
            try:
                return " ".join(str(msg.get(name, "")).split())
            except Exception:  # noqa: BLE001 - encabezado mal formado
                return ""

        uid = re.search(r"\bUID (\d+)", meta)[1]
        flags = (re.search(r"FLAGS \(([^)]*)\)", meta) or ["", ""])[1].lower()
        ts = 0.0
        if m := re.search(r'INTERNALDATE "([^"]+)"', meta):
            try:
                ts = datetime.strptime(m[1].strip(), "%d-%b-%Y %H:%M:%S %z").timestamp()
            except ValueError:
                pass
        if not ts:
            try:
                ts = parsedate_to_datetime(header("Date")).timestamp()
            except (TypeError, ValueError):
                pass
        body, files = self._content(msg)
        bulk = bool(header("List-Unsubscribe")) or header("Precedence").lower() in ("bulk", "list", "junk")
        return Mail(
            account=self.account, rid=f"{validity}-{uid}", sender=header("From"), subject=header("Subject"),
            date=header("Date"), snippet=" ".join(body.split())[:300], ts=ts, unread="\\seen" not in flags, bulk=bulk,
            to=header("To"), cc=header("Cc"), body=body, attachments=files, message_id=header("Message-ID"),
            references=header("References"),
            link="https://mail.hostinger.com/" if self.kind == "Hostinger" else "",
        )

    @staticmethod
    def _content(msg: EmailMessage) -> tuple[str, list[str]]:
        def text_of(part) -> str:
            try:
                return str(part.get_content())
            except Exception:  # noqa: BLE001 - codificación desconocida o correo cortado
                return (part.get_payload(decode=True) or b"").decode("utf-8", "replace")

        plain, html, files = [], [], []
        for part in msg.walk():
            if part.is_multipart():
                continue
            try:
                name = part.get_filename()
            except Exception:  # noqa: BLE001
                name = None
            if name or part.get_content_disposition() == "attachment":
                files.append(" ".join(str(name or "adjunto").split())[:120])
            elif part.get_content_type() == "text/plain":
                plain.append(text_of(part))
            elif part.get_content_type() == "text/html":
                html.append(text_of(part))
        text = "\n".join(plain).strip()
        return text or html_to_text("\n".join(html)), files

    def _fetch(self, conn, uids: list[int], validity: int, size: int) -> list[Mail]:
        out = []
        for i in range(0, len(uids), 20):
            group = ",".join(map(str, uids[i:i + 20]))
            # BODY.PEEK no marca el correo como leído
            data = self._ok(conn.uid("FETCH", group, f"(UID FLAGS INTERNALDATE BODY.PEEK[]<0.{size}>)"))
            for n, item in enumerate(data):
                if not isinstance(item, tuple):
                    continue
                after = data[n + 1] if n + 1 < len(data) and isinstance(data[n + 1], bytes) else b""
                meta = (item[0] + b" " + after).decode("ascii", "replace")
                if re.search(r"\bUID \d+", meta):
                    out.append(self._parse(meta, item[1], validity))
        return out

    def _uids(self, conn, *criteria: str) -> list[int]:
        data = self._ok(conn.uid("SEARCH", None, *criteria))
        return sorted(int(u) for u in (data[0] or b"").split())

    async def search(self, query: str, limit: int) -> tuple[list[Mail], list[str]]:
        q: Query = parse_query(query)

        def work(conn) -> list[Mail]:
            validity = self._open_inbox(conn)
            criteria = []
            if q.unread is not None:
                criteria.append("UNSEEN" if q.unread else "SEEN")
            if q.after:  # IMAP solo compara días: un día de margen; la hora exacta se revisa después
                criteria += ["SINCE", _imap_day(q.after - 86400)]
            if q.before:
                criteria += ["BEFORE", _imap_day(q.before + 86400)]
            for value in q.words:
                if term := _quoted(value):
                    criteria += ["TEXT", term]
            people = []
            for field_name, values in (("FROM", q.sender), ("TO", q.to), ("SUBJECT", q.subject)):
                for value in values:
                    if term := _quoted(value):
                        people += [field_name, term]
            uids = self._uids(conn, *([*criteria, *people] or ["ALL"]))
            if not uids and people:
                # Muchos servidores distinguen acentos ("nunez" no encuentra a "Núñez"): se revisa aquí
                uids = self._uids(conn, *(criteria or ["ALL"]))
            found: list[Mail] = []
            for i in range(len(uids), max(0, len(uids) - 200), -20):  # del más nuevo al más viejo
                for m in reversed(self._fetch(conn, uids[max(0, i - 20):i], validity, HEAD_BYTES)):
                    if q.matches(m) and (not q.attachment or m.attachments):
                        found.append(m)
                if len(found) >= limit:
                    break
            return sorted(found, key=lambda m: m.ts, reverse=True)[:limit]

        return await asyncio.to_thread(self._run, work), q.ignored

    async def get(self, rid: str) -> Mail:
        m = re.fullmatch(r"(\d+)-(\d+)", rid)
        if not m:
            raise MailNotFound(rid)

        def work(conn) -> Mail | None:
            if self._open_inbox(conn) != int(m[1]):  # el servidor renumeró el buzón: podría ser otro correo
                return None
            found = [x for x in self._fetch(conn, [int(m[2])], int(m[1]), FULL_BYTES) if x.rid == rid]
            return found[0] if found else None

        mail = await asyncio.to_thread(self._run, work)
        if mail is None:
            raise MailNotFound(rid)
        return mail

    async def changes(self, cursor, since, known):
        def work(conn) -> tuple[list[Mail], str]:
            validity = self._open_inbox(conn)
            uids = self._uids(conn, "ALL") if not cursor else []
            if not cursor:
                return [], f"{validity}:{uids[-1] if uids else 0}"
            old_validity, last = (int(x) for x in cursor.split(":"))
            if validity == old_validity:
                # "n:*" siempre devuelve al menos el último correo, aunque ya sea conocido: por eso se filtra
                new = [u for u in self._uids(conn, "UID", f"{last + 1}:*") if u > last]
                latest = max([last, *new])
                fresh = [u for u in new if not known(f"{validity}-{u}")]
                return self._fetch(conn, fresh, validity, HEAD_BYTES), f"{validity}:{latest}"
            # El servidor renumeró el buzón: se usa la hora de llegada
            uids = self._uids(conn, "ALL")
            recent = self._uids(conn, "SINCE", _imap_day(since - 86400))
            mails = [m for m in self._fetch(conn, recent[-500:], validity, HEAD_BYTES)
                     if m.ts >= since and not known(m.rid)]
            return mails, f"{validity}:{uids[-1] if uids else 0}"

        return await asyncio.to_thread(self._run, work)

    # ------------------------------------------------------------ escribir
    def _special_folder(self, conn, flag: str) -> str | None:
        """Nombre de la carpeta de Enviados o Borradores, según la marca oficial del servidor."""
        for item in self._ok(conn.list()):
            line = item.decode("utf-8", "replace") if isinstance(item, bytes) else ""
            m = re.match(r'\(([^)]*)\) (?:"(?:[^"\\]|\\.)*"|NIL) (.+)$', line.strip())
            if m and flag.lower() in m[1].lower().split():
                return m[2] if m[2].startswith('"') else f'"{m[2]}"'
        return None

    def _append(self, msg: EmailMessage, folder_flag: str, flags: str) -> bool:
        raw = msg.as_bytes(policy=email.policy.SMTP)

        def work(conn) -> bool:
            folder = self._special_folder(conn, folder_flag)
            if not folder:
                return False
            self._ok(conn.append(folder, flags, imaplib.Time2Internaldate(time.time()), raw))
            return True

        return self._run(work, retry=False)

    async def compose(self, draft: Draft, send: bool) -> str:
        msg = build_message(self.account, draft)

        def work() -> str:
            if not send:
                if not self._append(msg, "\\Drafts", "(\\Draft)"):
                    raise RuntimeError("No encontré la carpeta de borradores de ese buzón; no se guardó nada.")
                return ""
            conn = open_smtp(self.cfg, self.account, self._password())
            try:
                refused = conn.send_message(msg, from_addr=self.account, to_addrs=[*draft.to, *draft.cc])
            finally:
                try:
                    conn.quit()
                except (OSError, smtplib.SMTPException):
                    conn.close()
            notes = []
            if refused:
                notes.append("OJO: el servidor rechazó a " + ", ".join(refused) + "; los demás sí lo recibieron.")
            # Ya se envió: si falla la copia NO se marca error, para que nadie lo reintente y se mande dos veces
            try:
                saved = self._append(msg, "\\Sent", "(\\Seen)")
            except Exception:  # noqa: BLE001
                saved = False
            if not saved:
                notes.append("Sí se envió, pero no pude guardar la copia en Enviados. NO lo vuelvas a enviar.")
            return " ".join(notes)

        return await asyncio.to_thread(work)


def _imap_day(ts: float) -> str:
    """Fecha en el formato de IMAP, siempre con el mes en inglés."""
    d = datetime.fromtimestamp(max(0, ts))
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    return f"{d.day:02d}-{months[d.month - 1]}-{d.year}"


# ------------------------------------------------------------------ asistente para conectar
def setup() -> None:
    """Conecta un buzón de Hostinger (u otro IMAP). Primero prueba la contraseña; solo guarda si funciona."""
    print("\nConectar un buzón de tu dominio (Hostinger u otro con IMAP)")
    print("Gmail se conecta con jarvis-google, y Outlook/Microsoft con jarvis-microsoft.\n")
    try:
        account = valid_address(input("Dirección de correo completa: "))
    except ValueError as e:
        raise SystemExit(str(e)) from e
    if other := already_connected(account, "Hostinger"):
        if other != "IMAP":
            raise SystemExit(f"{account} ya está conectada como {other}.")
    cfg = dict(HOSTINGER)
    if input("¿El correo está en Hostinger? [S/n]: ").strip().lower().startswith("n"):
        cfg["imap"] = input("Servidor de entrada (IMAP): ").strip().lower()
        cfg["smtp"] = input("Servidor de salida (SMTP): ").strip().lower()
        cfg["smtp_port"] = 587 if input("Puerto de salida [465/587]: ").strip() == "587" else 465
        if not HOST.fullmatch(cfg["imap"]) or not HOST.fullmatch(cfg["smtp"]):
            raise SystemExit("El nombre de alguno de los servidores no es válido.")
    password = getpass.getpass("Contraseña de ese buzón (no se ve al escribir): ")
    if not password:
        raise SystemExit("No escribiste la contraseña; no se guardó nada.")
    try:
        print(f"Probando la entrada ({cfg['imap']})…")
        conn = open_imap(cfg, account, password)
        conn.select("INBOX", readonly=True)
        conn.logout()
        print(f"Probando la salida ({cfg['smtp']})… (no se envía nada)")
        open_smtp(cfg, account, password).quit()
    except BoxDown as e:
        raise SystemExit(f"\n✗ {e}\nEs la contraseña del buzón (no la de tu cuenta de Hostinger). No se guardó nada.") from e
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"\n✗ No pude conectarme ({type(e).__name__}). Revisa los servidores y tu internet. "
                         "No se guardó nada.") from e
    save_password(account, password)
    write_private(ACCOUNTS_DIR / f"{account}.json", json.dumps(cfg))
    print(f"\n✓ Conectado: {account}. La contraseña quedó en el Llavero de macOS.")
    print("Odelan lo detecta solo; no hace falta reiniciarlo.")
