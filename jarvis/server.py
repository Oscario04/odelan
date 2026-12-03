"""Servidor de Jarvis: panel web + WebSocket. Solo escucha en esta computadora."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import browser, google, mac_control, mail_tools, mailbox, proactive, projects, tools  # noqa: F401 - registran sus herramientas
from .agent import Agent
from .approvals import ApprovalBroker
from .config import ROOT, settings
from .llm import LLM
from .memory import Store
from .mail_watch import MailWatcher
from .telegram import TelegramBot

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("jarvis")
# httpx registra la URL completa de cada petición; en Telegram la URL incluye el token del bot. Nunca a los logs.
for _noisy in ("httpx", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

WEB = ROOT / "web"
ALLOWED_ORIGINS = {f"http://127.0.0.1:{settings.port}", f"http://localhost:{settings.port}"}

store = Store(settings.data_dir / "jarvis.db")
tools.bind(store)
projects.bind(store)
mailbox.bind(store)
llm = LLM()
broker = ApprovalBroker()
agent = Agent(store, llm, broker)

@asynccontextmanager
async def lifespan(_app):
    try:
        n = await projects.sync_knowledge(store)
        if n:
            log.info("Proyectos cargados en la memoria (%s fragmentos)", n)
    except Exception:  # noqa: BLE001
        log.exception("No pude cargar los proyectos")
    warm_task = asyncio.create_task(agent.warm_up())
    tg_task = asyncio.create_task(telegram_bot.run())
    pro_task = asyncio.create_task(proactive_engine.run())
    mail_task = asyncio.create_task(mail_watcher.run())
    yield
    warm_task.cancel()
    mail_task.cancel()
    pro_task.cancel()
    tg_task.cancel()
    await telegram_bot.close()
    await browser.shutdown()


app = FastAPI(title="Jarvis", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=WEB), name="static")

clients: set[WebSocket] = set()
_tasks: set[asyncio.Task] = set()


async def broadcast(event: dict) -> None:
    for ws in list(clients):
        try:
            await ws.send_json(event)
        except Exception:  # noqa: BLE001
            clients.discard(ws)


broker.add_listener(broadcast)
telegram_bot = TelegramBot(agent, broker, broadcast)
broker.add_listener(telegram_bot.on_broker)


async def notify_all(title: str, text: str) -> None:
    """Aviso proactivo por todos los canales: panel + voz (WebSocket), Telegram y notificación de macOS."""
    await broadcast({"type": "notify", "title": title, "text": text})
    await asyncio.to_thread(proactive.mac_notification, title, text)
    try:
        await telegram_bot.notify(f"🔔 {title}\n\n{text}")
    except Exception:  # noqa: BLE001
        log.exception("No pude avisar por Telegram")


proactive_engine = proactive.Proactive(store, agent, notify_all)
mail_watcher = MailWatcher(store, llm, telegram_bot)


async def run_chat(conv_id: str, text: str) -> None:
    async def emit(event: dict) -> None:
        await broadcast({**event, "conv_id": conv_id})

    await emit({"type": "user", "text": text})
    try:
        await agent.run(conv_id, text, emit)
    except Exception as e:  # noqa: BLE001
        log.exception("Error en el agente")
        await emit({"type": "error", "text": str(e)})


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(WEB / "index.html")


@app.get("/orb")
async def orb() -> FileResponse:
    return FileResponse(WEB / "orb.html")


@app.get("/api/avatar")
async def avatar() -> dict:
    return {"avatar": settings.avatar}


@app.get("/api/status")
async def status() -> dict:
    return {
        "models": llm.describe(),
        "knowledge": store.stats(),
        "pending_approvals": len(broker.pending),
        "google": google.status(),
        "correo": mail_watcher.status(),
        "telegram": telegram_bot.status(),
        "tools": {name: (t.risk if isinstance(t.risk, str) else "depende") for name, t in tools.REGISTRY.items()},
    }


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    # Solo el panel de Jarvis puede conectarse: evita que otra página web le dé órdenes.
    if ws.headers.get("origin") not in ALLOWED_ORIGINS:
        await ws.close(code=1008)
        return
    await ws.accept()
    clients.add(ws)
    for req in broker.pending_requests():
        await ws.send_json(req)
    try:
        while True:
            data = await ws.receive_json()
            kind = data.get("type")
            if kind == "chat":
                text = str(data.get("text", "")).strip()
                conv_id = str(data.get("conv_id") or "web")[:64]
                if text:
                    task = asyncio.create_task(run_chat(conv_id, text))
                    _tasks.add(task)
                    task.add_done_callback(_tasks.discard)
            elif kind == "approve":
                broker.resolve(str(data.get("id")), bool(data.get("approved")))
            elif kind == "voice_wake":  # lo llamaste: mientras habla, asegurar que el modelo esté listo
                task = asyncio.create_task(agent.warm_up(only_if_idle_s=300))
                _tasks.add(task)
                task.add_done_callback(_tasks.discard)
            elif kind == "voice_stop":
                await broadcast({"type": "voice_stop"})
            elif kind == "voice_levels":  # volumen de la frase que está sonando: mueve la boca del personaje
                try:
                    levels = [min(1.0, max(0.0, float(v))) for v in (data.get("levels") or [])[:5000]]
                    step, pos = float(data.get("step", 40)), float(data.get("pos", 0))
                except (TypeError, ValueError):
                    continue
                await broadcast({"type": "voice_levels", "levels": levels, "step": step, "pos": pos})
            elif kind == "voice_state":
                await broadcast(
                    {"type": "voice_state", "state": str(data.get("state", "idle")), "text": str(data.get("text", ""))[:500]}
                )
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(ws)


def main() -> None:
    log.info("Jarvis en http://%s:%s  (modelos: %s)", settings.host, settings.port, llm.describe())
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="warning")


if __name__ == "__main__":
    main()
