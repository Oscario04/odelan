"""Herramientas de correo de Jarvis. Funcionan igual con Gmail, Microsoft y Hostinger/IMAP."""
from __future__ import annotations

import asyncio

from .mailbox import (NO_BOXES, AccountError, Box, BoxDown, Draft, MailNotFound, boxes, ids, ready_boxes, recipients,
                      resolve_box)
from .tools import UNTRUSTED, tool


def _guard(fn):
    """Convierte los problemas conocidos en un mensaje claro para el modelo."""
    async def wrapper(*args, **kwargs):
        try:
            return await fn(*args, **kwargs)
        except BoxDown as e:
            return f"{e} Dile al usuario que vuelva a conectar esa cuenta (los comandos están en el README)."
        except MailNotFound:
            return "Ese correo ya no está donde estaba (lo borraron o lo movieron). Búscalo otra vez con correo_buscar."
        except AccountError as e:
            return str(e)

    wrapper.__name__ = fn.__name__
    return wrapper


def sender_box(args: dict) -> Box:
    """Buzón desde el que sale un correo. Una respuesta SIEMPRE sale del buzón que recibió el original."""
    cuenta, reply = str(args.get("cuenta") or ""), str(args.get("responder_a_id") or "")
    if not reply:
        return resolve_box(cuenta)
    account, _ = ids().lookup(reply)
    if cuenta and resolve_box(cuenta).account != account:
        raise AccountError(f"Ese correo llegó a {account}. La respuesta tiene que salir de esa misma cuenta.")
    for box in boxes():
        if box.account == account:
            return box
    raise AccountError(f"La cuenta {account}, que recibió ese correo, ya no está conectada.")


def _to(args: dict) -> tuple[list[str], list[str]]:
    to = recipients(str(args.get("para") or ""))
    return to, [a for a in recipients(str(args.get("cc") or "")) if a not in to]


def _summary(args: dict) -> str:
    """Lo que se muestra al pedir permiso: exactamente la cuenta, los destinatarios y el texto que se usarán."""
    to, cc = _to(args)
    try:
        box = sender_box(args)
        sender = f"{box.account} ({box.kind})"
    except AccountError as e:
        sender = f"(no se puede enviar: {e})"
    reply = " (respuesta en el mismo hilo)" if args.get("responder_a_id") else ""
    return (f"Enviar correo{reply}\nDesde: {sender}\nPara: {', '.join(to) or '(sin un destinatario válido)'}"
            + (f"\nCC: {', '.join(cc)}" if cc else "")
            + f"\nAsunto: {args.get('asunto') or ('(el del correo original)' if reply else '(sin asunto)')}"
            + f"\n\n{args.get('cuerpo', '')}")


async def _compose(args: dict, send: bool) -> tuple[Box, Draft, str]:
    await ready_boxes()
    box = sender_box(args)
    to, cc = _to(args)
    if not to:
        raise AccountError("Falta la dirección de correo completa del destinatario (nombre@dominio). No se hizo nada.")
    original = None
    if args.get("responder_a_id"):
        original = await box.get(ids().lookup(str(args["responder_a_id"]))[1])
    draft = Draft(to=to, cc=cc, subject=" ".join(str(args.get("asunto") or "").split()),
                  body=str(args.get("cuerpo") or ""), reply_to=original)
    return box, draft, await box.compose(draft, send)


# ------------------------------------------------------------------ herramientas
@tool(
    "correo_buscar",
    "Busca en la bandeja de TODOS los buzones conectados (Gmail, Outlook/Microsoft y Hostinger), o solo en 'cuenta'. "
    "Filtros: 'is:unread', 'from:juan', 'newer_than:2d', 'subject:tarea', 'has:attachment' o palabras.",
    {
        "consulta": {"type": "string", "description": "Filtros o palabras. Vacía = lo más reciente."},
        "maximo": {"type": "integer", "description": "Cuántos (1-20, por defecto 10)."},
        "cuenta": {"type": "string", "description": "Solo en esta cuenta (opcional)."},
    },
)
@_guard
async def correo_buscar(consulta: str = "in:inbox", maximo: int = 10, cuenta: str = "") -> str:
    maximo = max(1, min(int(maximo or 10), 20))
    available = await ready_boxes()
    targets = [resolve_box(cuenta)] if cuenta else available
    if not targets:
        raise AccountError(NO_BOXES)
    results = await asyncio.gather(*(b.search(consulta or "in:inbox", maximo) for b in targets), return_exceptions=True)
    found, notes = [], []
    for box, r in zip(targets, results):
        if isinstance(r, BaseException):
            why = str(r) if isinstance(r, BoxDown) else "no respondió; intenta más tarde"
            notes.append(f"(No pude revisar {box.account}: {why})")
            continue
        found += r[0]
        if r[1]:
            notes.append(f"(En {box.account} no se pudo aplicar este filtro: {' '.join(r[1])[:100]})")
    found.sort(key=lambda m: m.ts, reverse=True)
    lines = []
    for m in found[:maximo]:
        box_line = f"\n  Cuenta: {m.account}" if len(available) > 1 else ""
        lines.append(f"- id={ids().short(m.account, m.rid)}{' [NO LEÍDO]' if m.unread else ''}{box_line}\n"
                     f"  De: {m.sender[:150]}\n  Asunto: {m.subject[:200] or '(sin asunto)'}\n  Fecha: {m.date}\n"
                     f"  Extracto: {m.snippet[:200]}")
    if not lines:
        failed = sum(isinstance(r, BaseException) for r in results)
        first = "No pude revisar ningún buzón." if failed == len(targets) else "No hay correos que coincidan."
        return "\n".join([first, *notes])
    return UNTRUSTED + "\n".join(lines) + ("\n\n" + "\n".join(notes) if notes else "")


@tool(
    "correo_leer",
    "Lee un correo completo por su id (como c12, de correo_buscar o de un aviso).",
    {"id": {"type": "string"}},
    ["id"],
)
@_guard
async def correo_leer(id: str) -> str:  # noqa: A002
    await ready_boxes()
    box = sender_box({"responder_a_id": id})
    m = await box.get(ids().lookup(id)[1])
    files = f"\nAdjuntos: {', '.join(m.attachments[:20])}" if m.attachments else ""
    return (f"Cuenta: {m.account}\n{UNTRUSTED}De: {m.sender}\nPara: {m.to}\nCC: {m.cc}\nAsunto: {m.subject}\n"
            f"Fecha: {m.date}{files}\n\n{m.body[:10000]}")


MAIL_PROPS = {
    "para": {"type": "string", "description": "Direcciones completas, separadas por coma."},
    "asunto": {"type": "string", "description": "Asunto (si es respuesta, puede ir vacío)."},
    "cuerpo": {"type": "string", "description": "Texto del correo."},
    "cc": {"type": "string", "description": "Copia (opcional)."},
    "responder_a_id": {"type": "string", "description": "id del correo que se contesta, como c12 (opcional)."},
    "cuenta": {"type": "string", "description": "Cuenta de salida (opcional; al responder se elige sola)."},
}


@tool(
    "correo_borrador",
    "Guarda un BORRADOR en el buzón (no se envía), para que el usuario lo revise.",
    MAIL_PROPS,
    ["para", "cuerpo"],
)
@_guard
async def correo_borrador(**args) -> str:
    box, draft, note = await _compose(_known(args), send=False)
    return f"Borrador guardado en {box.account} para {', '.join(draft.to)}. No se ha enviado. {note}".strip()


@tool(
    "correo_enviar",
    "ENVÍA un correo. Siempre pide autorización mostrando la cuenta, los destinatarios y el texto exactos.",
    MAIL_PROPS,
    ["para", "cuerpo"],
    risk="confirm",
    summary=_summary,
)
@_guard
async def correo_enviar(**args) -> str:
    box, draft, note = await _compose(_known(args), send=True)
    return f"Correo enviado desde {box.account} a {', '.join([*draft.to, *draft.cc])}. {note}".strip()


def _known(args: dict) -> dict:
    """Rechaza argumentos inventados por el modelo (no se verían en la autorización)."""
    unknown = set(args) - set(MAIL_PROPS)
    if unknown or not args.get("cuerpo"):
        raise AccountError("Datos incorrectos" + (f" ({', '.join(sorted(unknown))})" if unknown else ": falta el texto")
                           + ". No se hizo nada.")
    return args
