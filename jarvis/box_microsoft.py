"""Buzones de Outlook.com y Microsoft 365, con Microsoft Graph (API oficial).

Conectar una cuenta:  uv run jarvis-microsoft   (repítelo para agregar más)
Necesita el "Id. de aplicación (cliente)" de una app registrada por ti en Microsoft Entra (ver README). No usa
contraseña ni secreto: inicias sesión en la página de Microsoft y Jarvis solo recibe un permiso que puedes retirar.

Permisos: Mail.ReadWrite (leer y guardar borradores), Mail.Send (enviar, SIEMPRE con tu "Sí") y User.Read (saber
qué cuenta es). Mail.ReadWrite también permitiría modificar o borrar, pero Jarvis no tiene ninguna función para eso.
"""
from __future__ import annotations

import asyncio
import re
import threading
import uuid
from datetime import datetime, timezone
from email.utils import formataddr
from urllib.parse import quote, urlsplit

import httpx

from .config import settings
from .mailbox import (Box, BoxDown, Draft, Mail, MailNotFound, already_connected, html_to_text, parse_query,
                      valid_address, write_private)

GRAPH = "https://graph.microsoft.com/v1.0"
AUTHORITY = "https://login.microsoftonline.com/common"
SCOPES = ["User.Read", "Mail.ReadWrite", "Mail.Send"]
ACCOUNTS_DIR = settings.data_dir / "microsoft_accounts"
CLIENT_FILE = settings.data_dir / "microsoft_client_id.txt"
FIELDS = ("id,subject,from,toRecipients,ccRecipients,receivedDateTime,bodyPreview,isRead,isDraft,hasAttachments,"
          "webLink,inferenceClassification,internetMessageId")

_locks: dict[str, threading.Lock] = {}


class GraphError(RuntimeError):
    def __init__(self, status: int, code: str) -> None:
        super().__init__(f"Microsoft respondió {status} ({code or 'sin detalle'})")
        self.status, self.code = status, code


# ------------------------------------------------------------------ sesión
def _app(cache):
    import msal

    if not CLIENT_FILE.exists():
        raise BoxDown("Falta el id. de aplicación de Microsoft.")
    return msal.PublicClientApplication(CLIENT_FILE.read_text().strip(), authority=AUTHORITY, token_cache=cache)


def _token(account: str) -> str:
    """Permiso vigente. Microsoft cambia el permiso de renovación con el uso: siempre se guarda el más nuevo."""
    import msal

    path = ACCOUNTS_DIR / f"{account}.json"
    with _locks.setdefault(account, threading.Lock()):
        if not path.exists():
            raise BoxDown(f"{account} no está conectada.")
        cache = msal.SerializableTokenCache()
        cache.deserialize(path.read_text())
        app = _app(cache)
        known = app.get_accounts()
        result = app.acquire_token_silent_with_error(SCOPES, account=known[0]) if known else None
        if cache.has_state_changed:
            write_private(path, cache.serialize())
        if result and "access_token" in result:
            return result["access_token"]
        code = (result or {}).get("error", "")
        if result is None or code in ("invalid_grant", "interaction_required", "consent_required", "login_required"):
            raise BoxDown(f"El permiso de Microsoft de {account} venció o fue revocado.")
        raise RuntimeError(f"Microsoft no pudo renovar el permiso ({code}).")


def microsoft_boxes() -> list[Box]:
    if not ACCOUNTS_DIR.exists():
        return []
    return [MicrosoftBox(f.stem) for f in sorted(ACCOUNTS_DIR.glob("*@*.json"))]


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(max(0, ts), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _person(value: dict | None) -> str:
    a = (value or {}).get("emailAddress") or {}
    name, address = " ".join((a.get("name") or "").split()), a.get("address") or ""
    if not address:
        return name
    try:
        return formataddr((name if name != address else "", address))
    except UnicodeError:
        return address


def _people(values: list | None) -> str:
    return ", ".join(p for p in map(_person, values or []) if p)


class MicrosoftBox(Box):
    kind = "Microsoft"
    renew = "uv run jarvis-microsoft"

    async def _api(self, method: str, url: str, **kw) -> dict:
        full = url if "://" in url else f"{GRAPH}/me/{url}"
        parts = urlsplit(full)
        # Los enlaces de "siguiente página" vienen en la respuesta: el permiso solo se manda a Microsoft Graph
        if parts.scheme != "https" or parts.netloc != "graph.microsoft.com":
            raise RuntimeError("Microsoft devolvió una dirección inesperada; no la usé.")
        token = await asyncio.to_thread(_token, self.account)
        headers = {"Authorization": f"Bearer {token}", **kw.pop("headers", {})}
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.request(method, full, headers=headers, **kw)
        if r.status_code >= 400:
            try:
                code = str(r.json()["error"]["code"])[:60]
            except (ValueError, KeyError, TypeError):
                code = ""
            if r.status_code == 401:
                raise BoxDown(f"Microsoft rechazó el permiso de {self.account}.")
            raise GraphError(r.status_code, code)
        return r.json() if r.content else {}

    def _mail(self, m: dict) -> Mail:
        try:
            ts = datetime.fromisoformat(m.get("receivedDateTime", "").replace("Z", "+00:00")).timestamp()
        except ValueError:
            ts = 0.0
        link = m.get("webLink") or ""
        return Mail(
            account=self.account, rid=m["id"], sender=_person(m.get("from")), subject=m.get("subject") or "",
            date=datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else "", snippet=m.get("bodyPreview") or "",
            ts=ts, unread=not m.get("isRead", True), bulk=m.get("inferenceClassification") == "other",
            to=_people(m.get("toRecipients")), cc=_people(m.get("ccRecipients")),
            message_id=m.get("internetMessageId") or "", link=link if link.startswith("https://") else "",
        )

    async def search(self, query: str, limit: int) -> tuple[list[Mail], list[str]]:
        q = parse_query(query)
        terms = [f"from:{_kql(v)}" for v in q.sender] + [f"to:{_kql(v)}" for v in q.to]
        terms += [f"subject:{_kql(v)}" for v in q.subject] + [_kql(v) for v in q.words]
        if terms:  # Graph no permite combinar $search con $filter: lo demás se revisa aquí
            params = {"$search": '"' + " AND ".join(terms) + '"', "$top": "50", "$select": FIELDS}
        else:
            # Para ordenar por fecha, receivedDateTime debe ser el primer filtro
            filters = [f"receivedDateTime ge {_iso(q.after)}"]
            if q.before:
                filters.append(f"receivedDateTime lt {_iso(q.before)}")
            if q.unread is not None:
                filters.append(f"isRead eq {'false' if q.unread else 'true'}")
            if q.attachment:
                filters.append("hasAttachments eq true")
            params = {"$filter": " and ".join(filters), "$orderby": "receivedDateTime desc", "$top": str(limit),
                      "$select": FIELDS}
        data = await self._api("GET", "mailFolders/inbox/messages", params=params)
        raw = [m for m in data.get("value", []) if not q.attachment or m.get("hasAttachments")]
        # from/to/subject ya los revisó Microsoft (p. ej. por nombre); aquí solo fecha y leído
        found = [x for x in map(self._mail, raw) if (q.unread is None or x.unread == q.unread)
                 and (not q.after or x.ts >= q.after) and (not q.before or x.ts < q.before)]
        return sorted(found, key=lambda x: x.ts, reverse=True)[:limit], q.ignored

    async def get(self, rid: str) -> Mail:
        path = f"messages/{quote(rid, safe='')}"
        try:
            raw = await self._api("GET", path, params={"$select": FIELDS + ",body"},
                                  headers={"Prefer": 'outlook.body-content-type="text"'})
        except GraphError as e:
            if e.status == 404:
                raise MailNotFound(rid) from e
            raise
        mail, body = self._mail(raw), raw.get("body") or {}
        text = body.get("content") or ""
        mail.body = html_to_text(text) if body.get("contentType") == "html" else text.strip()
        if raw.get("hasAttachments"):
            files = await self._api("GET", f"{path}/attachments", params={"$select": "name"})
            mail.attachments = [a.get("name") or "adjunto" for a in files.get("value", [])]
        return mail

    async def changes(self, cursor, since, known):
        if not cursor:
            # Punto de partida: desde este momento. Lo que aparezca aquí no se avisa.
            _, link = await self._round(None, int(datetime.now().timestamp()))
            return [], link
        try:
            raw, link = await self._round(cursor, since)
        except GraphError as e:
            if e.status != 410 and "syncstate" not in e.code.lower():
                raise
            raw, link = await self._round(None, since)  # el marcador venció: desde la última revisión
        seen: dict[str, dict] = {}
        for m in raw:  # Microsoft avisa que puede repetir correos, y también incluye los eliminados
            if "@removed" in m:
                seen.pop(m.get("id", ""), None)
            elif not m.get("isDraft") and m.get("receivedDateTime") and not known(m["id"]):
                seen[m["id"]] = m
        return sorted(map(self._mail, seen.values()), key=lambda x: x.ts), link

    async def _round(self, link: str | None, since: int) -> tuple[list[dict], str]:
        """Recorre todas las páginas de cambios y devuelve (correos, marcador para la próxima vez)."""
        out: list[dict] = []
        params = None
        if not link:
            link = "mailFolders/inbox/messages/delta"
            params = {"changeType": "created", "$filter": f"receivedDateTime ge {_iso(since)}", "$select": FIELDS}
        for _ in range(200):
            data = await self._api("GET", link, **({"params": params} if params else {}))
            params = None  # los enlaces siguientes ya incluyen los parámetros
            out += data.get("value", [])
            if data.get("@odata.deltaLink"):
                return out, data["@odata.deltaLink"]
            link = data.get("@odata.nextLink")
            if not link:
                break
        raise RuntimeError("Microsoft no terminó de mandar los cambios.")

    async def compose(self, draft: Draft, send: bool) -> str:
        fields = {
            "subject": draft.final_subject(),
            "body": {"contentType": "Text", "content": draft.body},
            "toRecipients": [{"emailAddress": {"address": a}} for a in draft.to],
            "ccRecipients": [{"emailAddress": {"address": a}} for a in draft.cc],
        }
        if draft.reply_to:
            # Microsoft crea la respuesta en el hilo; se reemplazan destinatarios y texto por EXACTAMENTE lo aprobado
            made = await self._api("POST", f"messages/{quote(draft.reply_to.rid, safe='')}/createReply")
            path = f"messages/{quote(made['id'], safe='')}"
            await self._api("PATCH", path, json={**fields, "bccRecipients": []})
            if send:
                await self._api("POST", f"{path}/send")
        elif send:
            await self._api("POST", "sendMail", json={"message": fields, "saveToSentItems": True})
        else:
            await self._api("POST", "messages", json=fields)
        return ""


def _kql(value: str) -> str:
    """Texto seguro para buscar: sin comillas ni operadores que cambien la consulta."""
    clean = re.sub(r"[^\w@.+\- ]", " ", value)
    words = [w for w in clean.split() if w.upper() not in ("AND", "OR", "NOT", "NEAR")]
    return "(" + " AND ".join(words) + ")" if len(words) > 1 else (words[0] if words else "correo")


# ------------------------------------------------------------------ asistente para conectar
def setup() -> None:
    """Conecta una cuenta de Outlook o Microsoft 365: tú inicias sesión en la página de Microsoft."""
    import msal

    print("\nConectar una cuenta de Outlook o Microsoft 365")
    current = CLIENT_FILE.read_text().strip() if CLIENT_FILE.exists() else ""
    if not current:
        print("Necesitas el 'Id. de aplicación (cliente)' de tu app de Microsoft Entra.")
        print("Los pasos están en el README, sección 'Outlook y Microsoft 365'. No es una contraseña.\n")
        current = input("Pega el Id. de aplicación (cliente): ").strip()
        try:
            current = str(uuid.UUID(current))
        except ValueError as e:
            raise SystemExit("Ese id. no es válido (se ve como 00000000-0000-0000-0000-000000000000).") from e
    cache = msal.SerializableTokenCache()
    app = msal.PublicClientApplication(current, authority=AUTHORITY, token_cache=cache)
    print("Se abrirá el navegador. Elige la cuenta que quieres agregar y revisa los permisos…")
    result = app.acquire_token_interactive(SCOPES, prompt="select_account", timeout=300)
    if "access_token" not in result:
        detail = str(result.get("error_description") or result.get("error") or "se canceló").splitlines()[0][:220]
        print(f"\n✗ Microsoft no dio el permiso: {detail}")
        print("Si dice que hace falta aprobación, tu organización debe autorizar la app. No se guardó nada.")
        raise SystemExit(1)
    headers = {"Authorization": f"Bearer {result['access_token']}"}
    me = httpx.get(f"{GRAPH}/me", params={"$select": "mail,userPrincipalName"}, headers=headers, timeout=30)
    inbox = httpx.get(f"{GRAPH}/me/mailFolders/inbox", params={"$select": "id"}, headers=headers, timeout=30)
    if me.status_code != 200 or inbox.status_code != 200:
        raise SystemExit(f"\n✗ La cuenta inició sesión, pero no pude abrir su buzón (código {inbox.status_code}). "
                         "Puede que no tenga correo de Outlook. No se guardó nada.")
    info = me.json()
    try:
        account = valid_address(info.get("mail") or info.get("userPrincipalName") or "")
    except ValueError as e:
        raise SystemExit("\n✗ Microsoft no indicó la dirección de correo. No se guardó nada.") from e
    if other := already_connected(account, "Microsoft"):
        raise SystemExit(f"\n{account} ya está conectada como {other}. No se guardó nada.")
    write_private(CLIENT_FILE.parent / "microsoft_accounts" / f"{account}.json", cache.serialize())
    if not CLIENT_FILE.exists():
        CLIENT_FILE.write_text(current)  # no es secreto: solo identifica a la app
    print(f"\n✓ Conectada: {account}")
    print("Odelan la detecta sola; no hace falta reiniciarlo.")
