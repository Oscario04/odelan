"""Control de Chrome con Playwright, en un perfil separado solo para Jarvis.

- Usa tu Chrome instalado, pero con su propio perfil (data/chrome-profile): no ve tus pestañas,
  cuentas ni contraseñas guardadas. Tú inicias sesión ahí solo en lo que quieras que use.
- Jarvis "ve" la página como texto + una lista numerada de elementos ([12] botón "Enviar").
- Riesgo por acción: leer y navegar es libre; enviar/comprar/publicar/borrar/aceptar pide tu "Sí".
- Nunca escribe en campos de contraseña, tarjeta o códigos de verificación. No descarga archivos.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
from typing import Any

from .config import settings
from .tools import UNTRUSTED, _is_public_url, tool

log = logging.getLogger("jarvis.browser")

PROFILE_DIR = settings.data_dir / "chrome-profile"
HEADLESS = os.getenv("JARVIS_BROWSER_HEADLESS", "0") == "1"

RISKY_WORDS = re.compile(
    r"\b(?:enviar|send|submit|publicar|post|tweet|comprar|buy|pagar|pay|checkout|ordenar|order|pedido|confirmar|confirm|"
    r"eliminar|delete|borrar|remove|quitar|aceptar|accept|acepto|agree|suscrib|subscribe|registr|sign ?up|crear cuenta|"
    r"reservar|book|transfer|donar|donate|instalar|install|descargar|download|autorizar|authori[sz]e|allow|permitir|"
    r"guardar|save|aplicar|apply|unirse|join|seguir|follow|me gusta|like|compartir|share|responder|reply|invitar|invite|"
    r"cancelar suscrip|darse de baja|unsubscribe|cerrar sesi[oó]n|log ?out|sign ?out)",
    re.IGNORECASE,
)
# Enlaces que hacen algo (no solo navegar)
RISKY_HREF = re.compile(r"log_?out|sign_?out|delete|remove|unsubscribe|checkout|/cart/add|/buy|/pay", re.IGNORECASE)
SENSITIVE_FIELD = re.compile(
    r"password|passwd|contrase|clave|cvv|cvc|csc|tarjeta|card|iban|clabe|cuenta bancaria|routing|swift|\bnip\b|\bpin\b|"
    r"otp|one-time|c[oó]digo de verificaci|verification code|2fa|ssn|curp|rfc|pasaporte|passport",
    re.IGNORECASE,
)
SENSITIVE_AUTOCOMPLETE = {"current-password", "new-password", "one-time-code", "cc-number", "cc-csc", "cc-exp",
                          "cc-exp-month", "cc-exp-year", "cc-name", "cc-type"}

SNAPSHOT_JS = r"""
() => {
  const sel = 'a[href], button, input:not([type=hidden]), textarea, select, [role=button], [role=link], [role=tab],' +
              '[role=menuitem], [role=checkbox], [role=searchbox], [role=textbox], [contenteditable=true], summary';
  document.querySelectorAll('[data-jarvis-id]').forEach(e => e.removeAttribute('data-jarvis-id'));
  const out = []; let id = 0;
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect(), st = getComputedStyle(el);
    if (r.width < 2 || r.height < 2 || st.visibility === 'hidden' || st.display === 'none') continue;
    if (r.bottom < -50 || r.top > innerHeight * 2) continue;
    id++;
    el.setAttribute('data-jarvis-id', String(id));
    const tag = el.tagName.toLowerCase(), type = (el.getAttribute('type') || '').toLowerCase();
    const label = el.labels && el.labels[0] ? el.labels[0].innerText : '';
    const text = (el.getAttribute('aria-label') || el.innerText || label || el.getAttribute('placeholder') ||
                  el.getAttribute('title') || el.getAttribute('alt') || (type === 'submit' ? el.value : '') || '')
                  .trim().replace(/\s+/g, ' ').slice(0, 80);
    out.push({
      id, tag, type, text, role: el.getAttribute('role') || '', name: el.getAttribute('name') || el.id || '',
      placeholder: el.getAttribute('placeholder') || '', autocomplete: (el.getAttribute('autocomplete') || '').toLowerCase(),
      href: tag === 'a' ? el.href : '', inForm: !!el.closest('form'),
      value: (tag === 'input' || tag === 'textarea') && type !== 'password' ? (el.value || '').slice(0, 40) : '',
    });
    if (id >= 120) break;
  }
  return { title: document.title, url: location.href, text: (document.body ? document.body.innerText : '').slice(0, 6000), elements: out };
}
"""

_state: dict[str, Any] = {"pw": None, "ctx": None, "page": None, "elements": {}, "url": "", "last_typed": None}
_lock = asyncio.Lock()


# ------------------------------------------------------------------ ciclo de vida
async def _get_page():
    ctx = _state["ctx"]
    if ctx is None:
        from playwright.async_api import async_playwright

        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        if _state["pw"] is None:
            _state["pw"] = await async_playwright().start()
        ctx = await _state["pw"].chromium.launch_persistent_context(
            str(PROFILE_DIR),
            channel="chrome",
            headless=HEADLESS,
            viewport=None,
            accept_downloads=False,
            args=["--no-first-run", "--no-default-browser-check"],
        )
        _state["ctx"] = ctx
        ctx.on("close", lambda _: _state.update(ctx=None, page=None, elements={}))
        ctx.on("page", lambda p: _state.update(page=p))  # seguir la pestaña nueva
    page = _state["page"]
    if page is None or page.is_closed():
        open_pages = [p for p in ctx.pages if not p.is_closed()]
        page = open_pages[-1] if open_pages else await ctx.new_page()
        _state["page"] = page
    return page


async def _with_page(fn):
    """Ejecuta fn(page) reintentando una vez si el usuario cerró Chrome."""
    async with _lock:
        for attempt in range(2):
            try:
                page = await _get_page()
                return await fn(page)
            except Exception as e:  # noqa: BLE001
                if attempt == 0 and "closed" in str(e).lower():
                    _state.update(ctx=None, page=None, elements={})
                    continue
                raise


async def _settle(page) -> None:
    try:
        await page.wait_for_load_state("domcontentloaded", timeout=10000)
    except Exception:  # noqa: BLE001
        pass
    await asyncio.sleep(0.8)


def _describe(e: dict) -> str:
    kind = {
        "a": "enlace", "button": "botón", "select": "lista", "textarea": "área de texto", "summary": "desplegable",
    }.get(e["tag"], "")
    if e["tag"] == "input":
        kind = {"submit": "botón", "button": "botón", "checkbox": "casilla", "radio": "opción",
                "search": "campo de búsqueda"}.get(e["type"], "campo de texto")
    if not kind:
        kind = {"button": "botón", "link": "enlace", "checkbox": "casilla", "searchbox": "campo de búsqueda",
                "textbox": "campo de texto"}.get(e["role"], e["role"] or e["tag"])
    extra = ""
    if e["href"]:
        extra = f" → {e['href'][:100]}"
    elif e["name"] and kind.startswith("campo"):
        extra = f" (name={e['name']})"
    if e["value"]:
        extra += f" [valor: {e['value']}]"
    return f'[{e["id"]}] {kind} "{e["text"] or e["placeholder"]}"{extra}'


async def _snapshot(page, text_limit: int = 3500) -> str:
    data = await page.evaluate(SNAPSHOT_JS)
    _state["elements"] = {e["id"]: e for e in data["elements"]}
    _state["url"] = data["url"]
    elements = "\n".join(_describe(e) for e in data["elements"]) or "(sin elementos interactivos visibles)"
    return (
        f"Página: {data['title']}\nURL: {data['url']}\n{UNTRUSTED}"
        f"Texto visible (extracto):\n{data['text'][:text_limit]}\n\n"
        f"Elementos interactivos (usa el número con navegador_clic / navegador_escribir):\n{elements}"
    )


# ------------------------------------------------------------------ reglas de riesgo
def _element(args: dict) -> dict | None:
    try:
        return _state["elements"].get(int(args.get("elemento", -1)))
    except (TypeError, ValueError):
        return None


def _is_sensitive(e: dict) -> bool:
    if e["type"] == "password" or e["autocomplete"] in SENSITIVE_AUTOCOMPLETE:
        return True
    return bool(SENSITIVE_FIELD.search(" ".join([e["name"], e["placeholder"], e["text"], e["autocomplete"]])))


def _is_search(e: dict | None) -> bool:
    if not e:
        return False
    return (
        e["type"] == "search" or e["role"] == "searchbox"
        or e["name"].lower() in {"q", "query", "search", "search_query", "buscar", "s", "k", "keywords"}
    )


def _click_risk(args: dict) -> str:
    e = _element(args)
    if e is None:
        return "confirm"
    if RISKY_WORDS.search(e["text"]) or RISKY_HREF.search(e["href"] or ""):
        return "confirm"
    is_link = e["tag"] == "a" and e["href"] and not e["href"].startswith("javascript:")
    if is_link:
        return "safe"
    submits = e["inForm"] and (e["tag"] == "button" and e["type"] in ("", "submit") or e["type"] == "submit")
    return "confirm" if submits else "safe"


def _click_summary(args: dict) -> str:
    e = _element(args)
    what = _describe(e) if e else f"elemento {args.get('elemento')} (desconocido)"
    return f"Hacer clic en Chrome:\n{what}\nPágina: {_state['url']}"


def _key_risk(args: dict) -> str:
    key = str(args.get("tecla", "")).lower()
    if key in ("enter", "return") and not _is_search(_state["last_typed"]):
        return "confirm"
    return "safe"


# ------------------------------------------------------------------ herramientas
@tool(
    "navegador_abrir",
    "Abre una dirección web en el Chrome de Odelan y devuelve lo que se ve (texto y elementos numerados). "
    "Úsalo para sitios interactivos o que requieren sesión; para solo leer un artículo usa leer_pagina.",
    {"url": {"type": "string"}},
    ["url"],
    risk=lambda a: "safe" if _is_public_url(str(a.get("url", ""))) else "confirm",
    summary=lambda a: f"Abrir en Chrome: {a.get('url')}"
    + ("" if _is_public_url(str(a.get("url", ""))) else "\n(dirección interna o no pública)"),
)
async def navegador_abrir(url: str) -> str:
    if not re.match(r"^https?://", url):
        if re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I):
            return "Solo puedo abrir direcciones http o https."
        url = "https://" + url

    async def run(page):
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await _settle(page)
        return await _snapshot(page)

    return await _with_page(run)


@tool("navegador_ver", "Muestra lo que hay ahora en la página abierta del Chrome de Odelan.", {})
async def navegador_ver() -> str:
    async def run(page):
        if page.url in ("about:blank", ""):
            return "Chrome está abierto pero sin página. Usa navegador_abrir."
        return await _snapshot(page, text_limit=6000)

    return await _with_page(run)


@tool(
    "navegador_clic",
    "Hace clic en un elemento de la página por su número (de la última vista). Los botones que envían, compran, "
    "publican, borran o aceptan piden autorización al usuario automáticamente.",
    {"elemento": {"type": "integer", "description": "Número del elemento, p. ej. 12"}},
    ["elemento"],
    risk=_click_risk,
    summary=_click_summary,
)
async def navegador_clic(elemento: int) -> str:
    async def run(page):
        loc = page.locator(f'[data-jarvis-id="{int(elemento)}"]')
        if await loc.count() == 0:
            return "Ese elemento ya no está en la página. Usa navegador_ver para actualizar la lista."
        await loc.first.click(timeout=10000)
        await _settle(page)
        return "Clic hecho.\n" + await _snapshot(_state["page"] or page)

    return await _with_page(run)


@tool(
    "navegador_escribir",
    "Escribe texto en un campo de la página (por su número). No envía el formulario. "
    "NUNCA sirve para contraseñas, tarjetas, cuentas bancarias ni códigos de verificación.",
    {
        "elemento": {"type": "integer"},
        "texto": {"type": "string"},
        "reemplazar": {"type": "boolean", "description": "Borrar lo que ya tenía el campo (por defecto sí)."},
    },
    ["elemento", "texto"],
)
async def navegador_escribir(elemento: int, texto: str, reemplazar: bool = True) -> str:
    e = _element({"elemento": elemento})
    if e is None:
        return "No conozco ese elemento. Usa navegador_ver primero."
    if _is_sensitive(e):
        return ("Ese campo es para contraseñas, pagos o códigos de verificación. No los manejo por seguridad: "
                "pídele al usuario que lo escriba él mismo en la ventana de Chrome.")

    async def run(page):
        loc = page.locator(f'[data-jarvis-id="{int(elemento)}"]').first
        if reemplazar:
            await loc.fill(texto, timeout=10000)
        else:
            await loc.press_sequentially(texto, timeout=10000)
        _state["last_typed"] = e
        return f'Escrito en {_describe(e)}. (No se ha enviado nada.)'

    return await _with_page(run)


@tool(
    "navegador_tecla",
    "Presiona una tecla en la página: Enter, Tab, Escape, ArrowDown, etc. Enter fuera de un buscador pide "
    "autorización porque puede enviar un formulario.",
    {"tecla": {"type": "string"}},
    ["tecla"],
    risk=_key_risk,
    summary=lambda a: f"Presionar {a.get('tecla')} en Chrome (puede enviar el formulario)\nPágina: {_state['url']}",
)
async def navegador_tecla(tecla: str) -> str:
    async def run(page):
        await page.keyboard.press(tecla)
        await _settle(page)
        return f"Tecla {tecla} presionada.\n" + await _snapshot(_state["page"] or page)

    return await _with_page(run)


@tool(
    "navegador_desplazar",
    "Desplaza la página hacia abajo o arriba para ver más contenido.",
    {"direccion": {"type": "string", "enum": ["abajo", "arriba"]}},
    ["direccion"],
)
async def navegador_desplazar(direccion: str = "abajo") -> str:
    async def run(page):
        await page.mouse.wheel(0, 900 if direccion != "arriba" else -900)
        await asyncio.sleep(0.6)
        return await _snapshot(page)

    return await _with_page(run)


@tool("navegador_atras", "Regresa a la página anterior.", {})
async def navegador_atras() -> str:
    async def run(page):
        await page.go_back(wait_until="domcontentloaded", timeout=20000)
        await _settle(page)
        return await _snapshot(page)

    return await _with_page(run)


async def shutdown() -> None:
    if _state["ctx"] is not None:
        await _state["ctx"].close()
    if _state["pw"] is not None:
        await _state["pw"].stop()
