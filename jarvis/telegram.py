"""Canal de Telegram: chatea con Jarvis desde el celular, manda notas de voz y autoriza acciones con botones.

- Sin servidor público: usa "long polling" (Jarvis pregunta a Telegram si hay mensajes nuevos).
- Privado: solo responde a la cuenta que se vincula con un código que aparece en tu panel/terminal.
- Las solicitudes de autorización de CUALQUIER canal (panel, voz, Telegram) llegan con botones ✅ / ❌.

Configuración: pon TELEGRAM_BOT_TOKEN en .env (se obtiene de @BotFather) y reinicia Jarvis.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
from collections.abc import Awaitable, Callable
from datetime import datetime

import httpx

from .config import settings

log = logging.getLogger("jarvis.telegram")

OWNER_FILE = settings.data_dir / "telegram_owner.json"
MAX_LEN = 4000
HELP = (
    "Soy Odelan. Escríbeme o mándame una nota de voz.\n\n"
    "Comandos:\n/nueva — empezar una conversación nueva\n/estado — ver si todo está conectado\n"
    "/correos — cuentas de correo vigiladas\n/avisos todos | importantes | no — qué correos te aviso\n\n"
    "Para pedirme algo sobre un correo, responde (deslizando) a su aviso.\n"
    "Cuando algo necesite tu autorización (enviar un correo, crear un evento…), te llegará un mensaje con "
    "botones ✅ / ❌."
)


class TelegramBot:
    def __init__(self, agent, broker, broadcast: Callable[[dict], Awaitable[None]]) -> None:
        self.agent = agent
        self.broker = broker
        self.broadcast = broadcast
        self.token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        self.username = ""
        self.owner: dict | None = json.loads(OWNER_FILE.read_text()) if OWNER_FILE.exists() else None
        # El código se conserva entre reinicios hasta que vincules (o hasta 5 intentos fallidos).
        self.pair_file = settings.data_dir / "telegram_pair_code"
        if self.pair_file.exists():
            self.pair_code = self.pair_file.read_text().strip()
        else:
            self._new_pair_code()
        self.pair_attempts = 0
        self.offset = 0
        self.conv_id = f"tg-{datetime.now():%Y%m%d}"
        self.approval_msgs: dict[str, int] = {}
        self.mail = None  # vigilante de correos (mail_watch.MailWatcher)
        self._whisper = None
        self._tasks: set[asyncio.Task] = set()
        self._client = httpx.AsyncClient(timeout=70)

    def _new_pair_code(self) -> None:
        self.pair_code = f"{secrets.randbelow(10**6):06d}"
        self.pair_file.write_text(self.pair_code)
        os.chmod(self.pair_file, 0o600)

    # ------------------------------------------------------------ estado
    @property
    def enabled(self) -> bool:
        return bool(self.token)

    def status(self) -> dict:
        if not self.enabled:
            return {"estado": "sin configurar"}
        if not self.owner:
            return {"estado": "esperando vinculación", "bot": f"@{self.username}", "codigo": self.pair_code}
        return {"estado": "vinculado", "bot": f"@{self.username}"}

    # ------------------------------------------------------------ API de Telegram
    async def api(self, method: str, **params) -> dict:
        r = await self._client.post(f"https://api.telegram.org/bot{self.token}/{method}", json=params)
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram {method}: {data.get('description')}")
        return data["result"]

    async def send(self, chat_id: int, text: str, **extra) -> dict | None:
        text = text or "(sin texto)"
        result = None
        for i in range(0, len(text), MAX_LEN):
            result = await self.api("sendMessage", chat_id=chat_id, text=text[i:i + MAX_LEN],
                                    disable_web_page_preview=True, **extra)
        return result

    # ------------------------------------------------------------ ciclo principal
    async def run(self) -> None:
        if not self.enabled:
            return
        while True:
            try:
                me = await self.api("getMe")
                self.username = me["username"]
                break
            except Exception as e:  # noqa: BLE001
                log.warning("No pude conectar con Telegram (%s); reintento en 30 s", e)
                await asyncio.sleep(30)
        if self.owner:
            log.info("Telegram listo: @%s (vinculado)", self.username)
        else:
            log.warning("Telegram: manda  /vincular %s  a @%s para vincular tu cuenta", self.pair_code, self.username)
        while True:
            try:
                updates = await self.api("getUpdates", offset=self.offset, timeout=50,
                                         allowed_updates=["message", "callback_query"])
            except Exception as e:  # noqa: BLE001 - sin internet, token inválido, etc.
                log.warning("Telegram: %s; reintento en 5 s", e)
                await asyncio.sleep(5)
                continue
            for u in updates:
                self.offset = u["update_id"] + 1
                task = asyncio.create_task(self._handle(u))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)

    async def _handle(self, u: dict) -> None:
        try:
            if "callback_query" in u:
                await self._on_callback(u["callback_query"])
            elif "message" in u:
                await self._on_message(u["message"])
        except Exception:  # noqa: BLE001
            log.exception("Error manejando un mensaje de Telegram")

    def _is_owner(self, user: dict) -> bool:
        return bool(self.owner) and user.get("id") == self.owner["user_id"]

    # ------------------------------------------------------------ mensajes
    async def _on_message(self, msg: dict) -> None:
        chat_id = msg["chat"]["id"]
        user = msg.get("from", {})
        text = (msg.get("text") or "").strip()

        if not self.owner:
            await self._pairing(chat_id, user, text)
            return
        if not self._is_owner(user):
            return  # Jarvis es privado: ignora a cualquier otra persona

        if text in ("/start", "/ayuda", "/help"):
            await self.send(chat_id, HELP)
            return
        if text == "/nueva":
            self.conv_id = f"tg-{datetime.now():%Y%m%d-%H%M%S}"
            await self.send(chat_id, "Listo, empezamos una conversación nueva.")
            return
        if text == "/estado":
            r = await self._client.get(f"http://127.0.0.1:{settings.port}/api/status")
            s = r.json()
            models = ", ".join(f"{m['provider']}: {m['model']}" for m in s["models"])
            await self.send(chat_id, f"Modelos: {models}\nGoogle: {s.get('google')}\n"
                                     f"Base de conocimiento: {sum(s['knowledge'].values())} fragmentos")
            return

        if self.mail and text == "/correos":
            await self.send(chat_id, self.mail.describe())
            return
        if self.mail and text.split(" ")[0] == "/avisos":
            mode = text.removeprefix("/avisos").strip().lower()
            if mode in ("todos", "importantes", "no"):
                self.mail.set_mode(mode)
            await self.send(chat_id, self.mail.describe())
            return

        voice = msg.get("voice") or msg.get("audio")
        if voice:
            await self.api("sendChatAction", chat_id=chat_id, action="typing")
            text = await self._transcribe(voice["file_id"])
            if not text:
                await self.send(chat_id, "No alcancé a entender la nota de voz.")
                return
            await self.send(chat_id, f"🎙️ «{text}»")
        if not text:
            await self.send(chat_id, "Por ahora entiendo texto y notas de voz.")
            return
        reply_to = (msg.get("reply_to_message") or {}).get("message_id")
        about = self.mail.context_for(reply_to) if self.mail else None
        if about == "":
            await self.send(chat_id, "Ese aviso tiene varios correos. Dime de quién es el que te interesa y lo busco.")
            return
        text += about or ""
        if datetime.now().strftime("%Y%m%d") not in self.conv_id:
            self.conv_id = f"tg-{datetime.now():%Y%m%d}"  # conversación nueva cada día
        await self._ask_agent(chat_id, text)

    async def _pairing(self, chat_id: int, user: dict, text: str) -> None:
        if text.startswith("/vincular"):
            code = text.removeprefix("/vincular").strip()
            if code == self.pair_code:
                self.owner = {"user_id": user["id"], "chat_id": chat_id, "name": user.get("first_name", "")}
                OWNER_FILE.write_text(json.dumps(self.owner))
                os.chmod(OWNER_FILE, 0o600)
                self.pair_file.unlink(missing_ok=True)
                log.info("Telegram vinculado con %s", self.owner["name"])
                await self.send(chat_id, "✓ Cuenta vinculada. Desde ahora solo te responderé a ti.\n\n" + HELP)
                return
            self.pair_attempts += 1
            if self.pair_attempts >= 5:  # evita adivinar el código
                self._new_pair_code()
                self.pair_attempts = 0
                log.warning("Demasiados intentos; nuevo código de vinculación: %s", self.pair_code)
            await self.send(chat_id, "Código incorrecto.")
            return
        await self.send(chat_id, "Odelan aún no está vinculado. Envía /vincular seguido del código "
                                 "que aparece en el panel de Odelan en tu computadora.")

    async def _ask_agent(self, chat_id: int, text: str) -> None:
        conv_id = self.conv_id
        done = asyncio.Event()

        async def typing():
            while not done.is_set():
                try:
                    await self.api("sendChatAction", chat_id=chat_id, action="typing")
                except Exception:  # noqa: BLE001
                    pass
                try:
                    await asyncio.wait_for(done.wait(), timeout=4.5)
                except asyncio.TimeoutError:
                    pass

        async def emit(event: dict) -> None:
            await self.broadcast({**event, "conv_id": conv_id})  # también se ve en el panel
            if event["type"] in ("assistant", "error"):
                done.set()
                prefix = "⚠️ " if event["type"] == "error" else ""
                await self.send(chat_id, prefix + (event.get("text") or ""))

        await self.broadcast({"type": "user", "text": text, "conv_id": conv_id})
        t = asyncio.create_task(typing())
        try:
            await self.agent.run(conv_id, text, emit)
        except Exception as e:  # noqa: BLE001
            done.set()
            await self.send(chat_id, f"⚠️ Error: {e}")
        finally:
            done.set()
            await t

    # ------------------------------------------------------------ notas de voz
    async def _transcribe(self, file_id: str) -> str:
        info = await self.api("getFile", file_id=file_id)
        r = await self._client.get(f"https://api.telegram.org/file/bot{self.token}/{info['file_path']}")
        r.raise_for_status()
        path = settings.data_dir / "tg_voice.oga"
        path.write_bytes(r.content)

        def decode() -> "np.ndarray":
            """Decodifica la nota de voz (Opus/OGG, M4A…) a 16 kHz mono, sin depender de faster-whisper."""
            import av
            import numpy as np

            chunks = []
            with av.open(str(path)) as container:
                resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
                for frame in container.decode(audio=0):
                    for out in resampler.resample(frame):
                        chunks.append(out.to_ndarray().reshape(-1))
                for out in resampler.resample(None):
                    chunks.append(out.to_ndarray().reshape(-1))
            return (np.concatenate(chunks).astype(np.float32) / 32768.0) if chunks else np.zeros(0, np.float32)

        def run():
            audio = decode()
            if audio.size == 0:
                return ""
            if self._whisper is None:
                from faster_whisper import WhisperModel

                self._whisper = WhisperModel(os.getenv("JARVIS_WHISPER_MODEL", "small"), device="cpu",
                                             compute_type="int8")
            segments, _ = self._whisper.transcribe(
                audio, language="es", beam_size=1, vad_filter=True,
                initial_prompt="Odelan, asistente personal. Correo, Gmail, calendario, agenda, Chrome.")
            return " ".join(s.text.strip() for s in segments).strip()

        try:
            return await asyncio.to_thread(run)
        except ImportError:
            return ""
        finally:
            path.unlink(missing_ok=True)

    # ------------------------------------------------------------ autorizaciones
    async def on_broker(self, ev: dict) -> None:
        if not (self.enabled and self.owner):
            return
        chat_id = self.owner["chat_id"]
        if ev["type"] == "approval_request":
            keyboard = {"inline_keyboard": [[
                {"text": "✅ Autorizar", "callback_data": f"ap:{ev['id']}:1"},
                {"text": "❌ No", "callback_data": f"ap:{ev['id']}:0"},
            ]]}
            text = f"🔐 Odelan pide autorización:\n\n{ev['summary'][:3500]}"
            m = await self.send(chat_id, text, reply_markup=keyboard)
            if m:
                self.approval_msgs[ev["id"]] = m["message_id"]
        elif ev["type"] == "approval_resolved":
            mid = self.approval_msgs.pop(ev["id"], None)
            if mid:
                verdict = "✅ Autorizado" if ev["approved"] else "❌ No autorizado"
                try:
                    await self.api("editMessageReplyMarkup", chat_id=chat_id, message_id=mid,
                                   reply_markup={"inline_keyboard": [[{"text": verdict, "callback_data": "x"}]]})
                except Exception:  # noqa: BLE001
                    pass

    async def _on_callback(self, cq: dict) -> None:
        if not self._is_owner(cq.get("from", {})):
            await self.api("answerCallbackQuery", callback_query_id=cq["id"], text="No autorizado")
            return
        parts = (cq.get("data") or "").split(":")
        if len(parts) == 3 and parts[0] == "ap":
            ok = self.broker.resolve(parts[1], parts[2] == "1")
            note = ("Autorizado" if parts[2] == "1" else "Cancelado") if ok else "Ya se había respondido"
            await self.api("answerCallbackQuery", callback_query_id=cq["id"], text=note)
        elif len(parts) == 2 and parts[0] == "ms" and parts[1].isdigit() and self.mail:
            await self.api("answerCallbackQuery", callback_query_id=cq["id"], text="Resumiendo…")
            chat_id = self.owner["chat_id"]
            await self.api("sendChatAction", chat_id=chat_id, action="typing")
            try:
                summary = await self.mail.summarize(int(parts[1]))
            except Exception as e:  # noqa: BLE001
                log.warning("No pude resumir un correo (%s)", type(e).__name__)
                summary = "No pude resumirlo en este momento. Inténtalo de nuevo."
            extra = {}
            if cq.get("message"):
                extra["reply_parameters"] = {"message_id": cq["message"]["message_id"],
                                             "allow_sending_without_reply": True}
            await self.send(chat_id, summary, **extra)
        else:
            await self.api("answerCallbackQuery", callback_query_id=cq["id"])

    async def notify(self, text: str) -> None:
        if self.enabled and self.owner:
            await self.send(self.owner["chat_id"], text)

    async def close(self) -> None:
        await self._client.aclose()
