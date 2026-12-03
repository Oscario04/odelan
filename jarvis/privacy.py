"""Protección de tus datos privados. Son reglas en código: no dependen de que el modelo obedezca.

1. Si en una conversación Jarvis ya leyó algo privado (correos, calendario, archivos, apps…), todo lo que pueda
   mandar datos a internet pide tu autorización y te muestra exactamente qué saldría. Así, un correo o una nota con
   instrucciones escondidas no puede hacer que Jarvis ponga tus datos en una dirección o en una búsqueda.
2. Lo que se lee o escribe en las apps de la Mac no se guarda en el historial ni en el registro de acciones.
"""
from __future__ import annotations

import json
import re

PRIVATE = {
    "correo_buscar", "correo_leer", "correo_borrador", "correo_enviar", "calendario_eventos", "calendario_crear",
    "resumen_del_dia", "leer_archivo", "listar_archivos", "ejecutar_comando",
}
NETWORK = {"buscar_web", "leer_pagina", "navegador_abrir", "navegador_escribir", "navegador_clic", "navegador_tecla"}
MAX_SHOWN = 1500  # lo que sale debe caber completo en la autorización (también en Telegram)
NOT_SAVED = "(contenido de la app, no se guarda)"


def is_mac(name: str) -> bool:
    return name.startswith("mac_")


def needs_permission(name: str, used: set[str]) -> bool:
    return name in NETWORK and any(u in PRIVATE or is_mac(u) for u in used)


def outgoing(name: str, args: dict, own_summary) -> str | None:
    """Qué saldría a internet, completo. None = es demasiado largo para revisarlo.
    No consulta la red: hasta preguntar por un dominio (DNS) podría filtrar lo que lleve escrito."""
    if name == "buscar_web":
        what = f"Buscar en internet:\n{args.get('consulta', '')}"
    elif name in ("leer_pagina", "navegador_abrir"):
        what = f"Abrir en internet:\n{args.get('url', '')}"
    elif name == "navegador_escribir":
        what = f"Escribir en Chrome (elemento {args.get('elemento')}):\n{args.get('texto', '')}"
    else:
        what = own_summary(args)  # clic y tecla: solo usan lo que ya se sabe de la página
    if len(what) > MAX_SHOWN:
        return None
    return "Odelan ya leyó información privada en esta conversación. Revisa que no salga nada tuyo.\n" + what


def saved_args(name: str, args: dict) -> dict:
    """De las apps solo se guardan datos sin contenido. Lista fija: un dato inventado podría traer texto privado."""
    if not is_mac(name):
        return args
    safe = {k: args[k] for k in ("menus", "reemplazar") if isinstance(args.get(k), bool)}
    if args.get("app") in ("Notas", "Calculadora", "TextEdit"):
        safe["app"] = args["app"]
    if re.fullmatch(r"s\d{1,9}\.\d{1,4}", str(args.get("id", ""))):
        safe["id"] = args["id"]
    return safe


def saved_message(message: dict) -> dict:
    """Copia del mensaje del asistente sin lo que escribe en las apps."""
    calls = message.get("tool_calls")
    if not calls or not any(is_mac(c["function"]["name"]) for c in calls):
        return message
    out = []
    for c in calls:
        f = c["function"]
        if is_mac(f["name"]):
            try:
                args = saved_args(f["name"], dict(json.loads(f["arguments"])))
            except (ValueError, TypeError):  # mal formado: no se guarda nada
                args = {}
            f = {**f, "arguments": json.dumps(args, ensure_ascii=False)}
        out.append({**c, "function": f})
    return {**message, "tool_calls": out}
