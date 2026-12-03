"""Gmail y Google Calendar con las APIs oficiales (gratis).

Permisos mínimos que se piden a Google:
- gmail.readonly  → buscar y leer correos
- gmail.compose   → crear borradores y enviar (enviar SIEMPRE pide tu "Sí")
- calendar.events → ver y crear eventos (crear SIEMPRE pide tu "Sí")
Jarvis no puede borrar correos ni cambiar la configuración de tu cuenta.

Conectar una cuenta:  uv run jarvis-google   (repítelo para agregar más cuentas de Gmail)
Cada cuenta tiene su propio permiso en data/google_accounts/. La primera es la principal: de ahí salen los
correos nuevos (si no se indica otra) y su calendario es el que se usa.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import threading
from datetime import datetime, timedelta
from email.utils import getaddresses

import httpx

from .config import settings
from .mailbox import AccountError, already_connected, html_to_text, write_private
from .tools import UNTRUSTED, tool

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/calendar.events",
]
CLIENT_FILE = settings.data_dir / "google_client.json"
LEGACY_TOKEN = settings.data_dir / "google_token.json"  # versión de una sola cuenta: se migra sola
ACCOUNTS_DIR = settings.data_dir / "google_accounts"
PRIMARY_FILE = ACCOUNTS_DIR / "principal.txt"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
CAL = "https://www.googleapis.com/calendar/v3/calendars/primary"

NOT_CONNECTED = (
    "Google no está conectado todavía. Dile al usuario que corra en la terminal: "
    "cd ~/jarvis && uv run jarvis-google  (las instrucciones están en el README)."
)

_creds: dict = {}  # correo → credenciales
_creds_lock = asyncio.Lock()
_file_lock = threading.Lock()


# ------------------------------------------------------------------ cuentas
def accounts() -> list[str]:
    """Cuentas conectadas; la principal va primero."""
    if not ACCOUNTS_DIR.exists():
        return []
    found = sorted(f.stem for f in ACCOUNTS_DIR.glob("*@*.json"))
    main = PRIMARY_FILE.read_text().strip() if PRIMARY_FILE.exists() else ""
    return ([main] if main in found else []) + [a for a in found if a != main]


def _profile_email(token: str) -> str:
    r = httpx.get(f"{GMAIL}/profile", headers={"Authorization": f"Bearer {token}"}, timeout=30)
    r.raise_for_status()
    email = r.json()["emailAddress"].strip().lower()
    if not re.fullmatch(r"[a-z0-9._%+'-]+@[a-z0-9.-]+", email):
        raise RuntimeError("Google devolvió una dirección de correo no válida.")
    return email


def _save_account(creds) -> str:
    email = _profile_email(creds.token)
    if other := already_connected(email, "Gmail"):
        raise SystemExit(f"{email} ya está conectada como {other}. No se guardó nada.")
    first = not accounts()
    write_private(ACCOUNTS_DIR / f"{email}.json", creds.to_json())
    if first:
        write_private(PRIMARY_FILE, email)
    return email


def _migrate() -> None:
    """Pasa la cuenta que ya estaba conectada al formato de varias cuentas (sin volver a autorizar)."""
    with _file_lock:
        if not LEGACY_TOKEN.exists():
            return
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        creds = Credentials.from_authorized_user_info(json.loads(LEGACY_TOKEN.read_text()), SCOPES)
        if not creds.valid:
            creds.refresh(Request())
        _save_account(creds)
        LEGACY_TOKEN.unlink()  # ya quedó guardada en google_accounts/


def resolve_account(cuenta: str = "") -> str:
    """Convierte lo que diga el usuario ("la del trabajo@…", "escuela") en una cuenta conectada."""
    available = accounts()
    if not available:
        raise NotConnected(NOT_CONNECTED)
    wanted = (cuenta or "").strip().lower()
    if not wanted:
        return available[0]
    if wanted in available:
        return wanted
    matches = [a for a in available if wanted in a]
    if len(matches) == 1:
        return matches[0]
    raise AccountError(f"No sé cuál es la cuenta '{cuenta}'. Cuentas conectadas: {', '.join(available)}.")


# ------------------------------------------------------------------ autenticación
def setup() -> None:
    """Conecta una cuenta de Gmail: abre el navegador para que tú la elijas y autorices a Jarvis."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not CLIENT_FILE.exists():
        from pathlib import Path
        import shutil

        found = sorted(Path.home().glob("Downloads/client_secret*.json"), key=lambda f: f.stat().st_mtime)
        if found:
            shutil.copy(found[-1], CLIENT_FILE)
            os.chmod(CLIENT_FILE, 0o600)
            print(f"✓ Usando las credenciales que descargaste: {found[-1].name}")
    if not CLIENT_FILE.exists():
        print(f"\nFalta el archivo de credenciales de Google:\n  {CLIENT_FILE}\n")
        print("Sigue la sección 'Conectar Gmail y Calendar' del README para descargarlo, guárdalo con ese nombre")
        print("y vuelve a correr:  uv run jarvis-google\n")
        raise SystemExit(1)
    try:
        _migrate()  # primero la cuenta que ya estaba, para que siga siendo la principal
    except Exception as e:  # noqa: BLE001 - p. ej. permiso vencido: se conecta de nuevo aquí mismo
        print(f"La conexión anterior ya no sirve ({type(e).__name__}); elige esa misma cuenta para renovarla.")
        LEGACY_TOKEN.rename(LEGACY_TOKEN.with_suffix(".vencido"))
    if accounts():
        print("Cuentas conectadas:", ", ".join(accounts()))
        print("En el navegador elige la cuenta que quieres AGREGAR (o una de estas para renovar su permiso).\n")
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES)
    creds = flow.run_local_server(port=0, prompt="select_account consent", open_browser=True)
    email = _save_account(creds)
    print(f"\n✓ Conectada: {email}" + (" (principal)" if accounts()[0] == email else ""))
    print("Cuentas en total:", ", ".join(accounts()))
    print("Odelan la detecta solo; no hace falta reiniciarlo.")


def _load_and_refresh(account: str):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    path = ACCOUNTS_DIR / f"{account}.json"
    if not path.exists():
        _creds.pop(account, None)
        return None
    stamp = path.stat().st_mtime_ns
    cached = _creds.get(account)
    if cached is None or cached[0] != stamp:  # nueva, o se renovó el permiso con jarvis-google
        cached = (stamp, Credentials.from_authorized_user_info(json.loads(path.read_text()), SCOPES))
    creds = cached[1]
    if not creds.valid:
        if not creds.refresh_token:
            return None
        creds.refresh(Request())
        write_private(path, creds.to_json())
        stamp = path.stat().st_mtime_ns
    _creds[account] = (stamp, creds)
    return creds


class NotConnected(Exception):
    """La cuenta no está conectada, o su permiso venció o fue revocado."""


class GoogleError(RuntimeError):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"Google respondió {status}: {detail}")
        self.status = status


async def _token(account: str = "") -> str:
    from google.auth.exceptions import RefreshError

    async with _creds_lock:
        try:
            if LEGACY_TOKEN.exists():
                await asyncio.to_thread(_migrate)
            account = account or resolve_account()
            creds = await asyncio.to_thread(_load_and_refresh, account)
        except RefreshError as e:  # permiso vencido o revocado (no un simple corte de internet)
            raise NotConnected(f"El permiso de Google de {account or 'la cuenta'} venció o fue revocado. "
                               + NOT_CONNECTED) from e
    if creds is None:
        raise NotConnected(NOT_CONNECTED)
    return creds.token


async def ready() -> list[str]:
    """Cuentas conectadas, migrando antes la versión de una sola cuenta si hace falta."""
    if LEGACY_TOKEN.exists():
        async with _creds_lock:
            await asyncio.to_thread(_migrate)
    return accounts()


async def _api(method: str, url: str, account: str = "", **kwargs) -> dict:
    headers = {"Authorization": f"Bearer {await _token(account)}"}
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.request(method, url, headers=headers, **kwargs)
    if r.status_code >= 400:
        raise GoogleError(r.status_code, r.text[:300])
    return r.json() if r.content else {}


def _guard(fn):
    """Convierte 'no conectado' en un mensaje claro para el modelo."""
    async def wrapper(*args, **kwargs):
        try:
            return await fn(*args, **kwargs)
        except (NotConnected, AccountError) as e:
            return str(e)

    wrapper.__name__ = fn.__name__
    return wrapper


# ------------------------------------------------------------------ utilidades de correo
def _b64d(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def _body(payload: dict) -> str:
    plain, html = [], []

    def walk(part):
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if data and mime == "text/plain":
            plain.append(_b64d(data))
        elif data and mime == "text/html":
            html.append(_b64d(data))
        for sub in part.get("parts", []) or []:
            walk(sub)

    walk(payload)
    if plain:
        return "\n".join(plain).strip()
    return html_to_text("\n".join(html))


def _headers(msg: dict) -> dict:
    return {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}


def _local_tz():
    return datetime.now().astimezone().tzinfo


def _rfc3339(value: str) -> str:
    """Acepta '2026-11-28 10:00', '2026-11-28T10:00' o con zona; devuelve RFC3339 con la zona local."""
    dt = datetime.fromisoformat(value.strip().replace(" ", "T"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_local_tz())
    return dt.isoformat()


def _recipients(*fields: str) -> list[str]:
    return [addr for _, addr in getaddresses([f for f in fields if f]) if addr]


# ------------------------------------------------------------------ Calendar
@tool(
    "calendario_eventos",
    "Lista los eventos del calendario principal entre dos fechas (formato 'AAAA-MM-DD' o 'AAAA-MM-DD HH:MM', "
    "hora local). Por defecto, de hoy a 7 días.",
    {"desde": {"type": "string"}, "hasta": {"type": "string"}, "buscar": {"type": "string", "description": "Texto a buscar (opcional)."}},
)
@_guard
async def calendario_eventos(desde: str = "", hasta: str = "", buscar: str = "") -> str:
    now = datetime.now().astimezone()
    start = _rfc3339(desde) if desde else now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    end = _rfc3339(hasta) if hasta else (now + timedelta(days=7)).isoformat()
    params = {"timeMin": start, "timeMax": end, "singleEvents": "true", "orderBy": "startTime", "maxResults": 50}
    if buscar:
        params["q"] = buscar
    data = await _api("GET", f"{CAL}/events", params=params)
    items = data.get("items", [])
    if not items:
        return "No hay eventos en ese rango."
    lines = []
    for e in items:
        s = e.get("start", {}).get("dateTime") or e.get("start", {}).get("date", "")
        f = e.get("end", {}).get("dateTime") or e.get("end", {}).get("date", "")
        where = f" · {e['location']}" if e.get("location") else ""
        lines.append(f"- {s} → {f}: {e.get('summary', '(sin título)')}{where} (id={e.get('id')})")
    return UNTRUSTED + "\n".join(lines)


def _event_summary(a: dict) -> str:
    inv = ", ".join(_recipients(a.get("invitados", "")))
    return (f"Crear evento en tu Google Calendar\nTítulo: {a.get('titulo', '')}\nInicio: {a.get('inicio', '')}\n"
            f"Fin: {a.get('fin', '')}" + (f"\nLugar: {a['lugar']}" if a.get("lugar") else "")
            + (f"\nInvitados (recibirán una invitación): {inv}" if inv else "")
            + (f"\nDescripción: {a['descripcion']}" if a.get("descripcion") else ""))


@tool(
    "calendario_crear",
    "Crea un evento en el calendario principal. Fechas en hora local: 'AAAA-MM-DD HH:MM'. Siempre pide autorización.",
    {
        "titulo": {"type": "string"},
        "inicio": {"type": "string"},
        "fin": {"type": "string"},
        "descripcion": {"type": "string"},
        "lugar": {"type": "string"},
        "invitados": {"type": "string", "description": "Correos separados por coma (opcional; les llega invitación)."},
    },
    ["titulo", "inicio", "fin"],
    risk="confirm",
    summary=_event_summary,
)
@_guard
async def calendario_crear(titulo: str, inicio: str, fin: str, descripcion: str = "", lugar: str = "",
                           invitados: str = "") -> str:
    body = {"summary": titulo, "start": {"dateTime": _rfc3339(inicio)}, "end": {"dateTime": _rfc3339(fin)}}
    if descripcion:
        body["description"] = descripcion
    if lugar:
        body["location"] = lugar
    guests = _recipients(invitados)
    if guests:
        body["attendees"] = [{"email": g} for g in guests]
    params = {"sendUpdates": "all" if guests else "none"}
    e = await _api("POST", f"{CAL}/events", params=params, json=body)
    return f"Evento creado: {e.get('summary')} ({e.get('start', {}).get('dateTime')}). Enlace: {e.get('htmlLink')}"


def status() -> str:
    if accounts() or LEGACY_TOKEN.exists():
        return "conectado"
    return "falta credencial" if not CLIENT_FILE.exists() else "falta autorizar"
