"""Modo voz: "Odelan" (o "Hey Odelan") → escucha → transcribe → responde hablando, con un orbe flotante.

Todo es local y gratis:
- Palabra de activación: detector propio + Whisper (wake.py). El audio nunca sale de la Mac.
- Voz a texto: Whisper (faster-whisper) en la Mac.
- Texto a voz: Kokoro (voz neuronal local); si falla, las voces de macOS (`say`).

Se conecta al servidor de Odelan (que debe estar corriendo) como un canal más, igual que el panel web.
Uso:  uv run jarvis-voz
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import threading
import time

import numpy as np

from . import wake
from .config import settings

log = logging.getLogger("jarvis.voz")

SR = 16000
FRAME = 1280  # 80 ms, lo que espera openWakeWord
FRAME_S = FRAME / SR
CONV_PREFIX = "voz"  # cada vez que lo llamas es una conversación nueva: voz-<hora>
SERVER = f"{settings.host}:{settings.port}"
ORIGIN = f"http://{SERVER}"

# Palabra de activación (ver wake.py): si el detector pasa este umbral, Whisper revisa si de verdad dijiste "Odelan".
# Súbelo si revisa demasiado (gasta batería); bájalo si no te oye.
NAME_THRESHOLD = float(os.getenv("JARVIS_NAME_THRESHOLD", "0.5"))
# Mientras Odelan habla, su propia voz entra al micrófono: se pide una señal más clara
# (así Whisper no le roba CPU a la voz y no se oye cortada).
INTERRUPT_THRESHOLD = float(os.getenv("JARVIS_NAME_INTERRUPT", "0.7"))
NAME_PAUSE = 8  # cuadros de 80 ms entre una revisión y la siguiente
# Cada revisión con Whisper gasta batería: como máximo estas por minuto. Las últimas se reservan para señales muy claras.
CHECKS_PER_MIN = int(os.getenv("JARVIS_NAME_CHECKS", "8"))
CLEAR = 0.95
VOICE_MIN = 0.5  # qué tan seguro debe estar el detector de voz (Silero) de que alguien habla
# Núcleos de CPU para la voz y para Whisper (la Mac M4 tiene 4 rápidos): no se pisan entre sí.
CPU_THREADS = int(os.getenv("JARVIS_CPU_THREADS", "4"))
MIC_THRESHOLD = float(os.getenv("JARVIS_MIC_THRESHOLD", "500"))
VOICE = os.getenv("JARVIS_VOICE", "Reed (Español (México))")
VOICE_RATE = os.getenv("JARVIS_VOICE_RATE", "185")
WHISPER_MODEL = os.getenv("JARVIS_WHISPER_MODEL", "small")
FOLLOW_UP_S = float(os.getenv("JARVIS_FOLLOW_UP_S", "4"))


def _whisper_prompt() -> str:
    try:
        from .projects import vocabulary

        return "Hey Odelan. Odelan, asistente personal. Proyectos: " + vocabulary() + "."
    except Exception:  # noqa: BLE001
        return "Hey Odelan. Odelan, asistente personal."


WHISPER_PROMPT = _whisper_prompt()
# Segundos de silencio para dar por terminada tu frase (súbelo si te corta cuando haces pausas).
SILENCE_END_S = float(os.getenv("JARVIS_SILENCE_END_S", "2.0"))
# Si la frase quedó a medias ("…sobre qué es una"), seguir escuchando hasta estos segundos más.
# Tras este silencio se empieza a transcribir por adelantado (si sigues hablando, se descarta).
EARLY_TRANSCRIBE_S = 0.7
THINKING_PAUSE_S = float(os.getenv("JARVIS_THINKING_PAUSE_S", "4"))
# Duración máxima de una sola intervención (para explicar algo largo con calma).
MAX_UTTERANCE_S = float(os.getenv("JARVIS_MAX_UTTERANCE_S", "120"))
INCOMPLETE_END = {
    "y", "e", "o", "u", "ni", "de", "del", "a", "al", "en", "con", "sin", "por", "para", "sobre", "entre", "hacia",
    "que", "qué", "como", "cómo", "cuando", "donde", "pero", "porque", "pues", "si", "aunque",
    "el", "la", "los", "las", "un", "una", "unos", "unas", "lo", "mi", "mis", "tu", "tus", "su", "sus",
    "este", "esta", "estos", "estas", "ese", "esa", "más", "muy", "le", "les", "me", "te", "se", "nos", "es", "son",
    "quiero", "necesito", "dime", "busca", "hazme", "manda", "envía", "agenda", "recuérdame",
}
CHIME = "/System/Library/Sounds/Tink.aiff"

# Boca del personaje: un valor de volumen cada tantos milisegundos.
LEVEL_STEP_MS = 40
AFPLAY_DELAY_MS = 400  # aproximado: afplay (respaldo) no dice cuándo empieza a sonar

# Voz neuronal local (Kokoro). JARVIS_TTS=macos para usar la voz clásica de la Mac.
TTS_ENGINE = os.getenv("JARVIS_TTS", "kokoro").lower()
KOKORO_VOICE = os.getenv("JARVIS_KOKORO_VOICE", "em_alex")
KOKORO_SPEED = float(os.getenv("JARVIS_KOKORO_SPEED", "1.0"))
TTS_DIR = settings.data_dir / "tts"
KOKORO_FILES = {
    "kokoro-v1.0.int8.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx",
    "voices-v1.0.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
}

YES = {"sí", "si", "autorizo", "adelante", "hazlo", "confirmo", "procede", "dale", "claro", "ok", "okay",
       "exacto", "correcto", "afirmativo", "simón"}
NO_WORDS = {"no", "cancela", "cancelar", "detente", "alto", "nel", "nop", "negativo"}
# Frases cortas que terminan la sesión de voz sin pasar por el modelo.
STOP_RE = re.compile(
    r"\b(ci[eé]rrate|cierra|c[aá]llate|ad[ií][oó]s|eso es todo|es todo|ya no|duerme|du[eé]rmete|descansa|"
    r"det[eé]nte|termina|apaga|nada m[aá]s|ya est[aá]|gracias)\b", re.IGNORECASE)

def mouth_levels(audio: np.ndarray, sr: int, step_ms: int = LEVEL_STEP_MS) -> list[float]:
    """Cuánto abrir la boca (0 = cerrada, 1 = abierta) cada step_ms, según el volumen de la voz."""
    n = max(1, int(sr * step_ms / 1000))
    padded = np.pad(audio, (0, -len(audio) % n)).reshape(-1, n)
    rms = np.sqrt(np.mean(padded**2, axis=1))
    return [round(float(v), 2) for v in np.clip((rms - 0.012) * 6.5, 0, 1)]


# ------------------------------------------------------------------ utilidades de texto
def for_speech(text: str, limit: int | None = None) -> str:
    """Prepara el texto para decirlo en voz alta: quita markdown, enlaces y emojis; convierte listas en frases.
    Por voz se dice la respuesta COMPLETA (limit solo se usa para avisos cortos, como las autorizaciones)."""
    t = re.sub(r"```.*?```", " El código se lo dejé escrito en el panel. ", text, flags=re.DOTALL)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    t = re.sub(r"https?://\S+", "el enlace", t)
    t = re.sub(r"\n+\s*(?:[-•*]|\d+[.)])?\s*", ". ", t)  # cada renglón o viñeta = una frase
    t = re.sub(r"[*_`#>|]", "", t)
    t = re.sub(r"[\U0001F000-\U0001FFFF\u2600-\u27BF]", "", t)
    t = re.sub(r"([.!?:;,])\s*\.(\s|$)", r"\1\2", t)  # evita ". ." al unir renglones
    t = re.sub(r"\s+", " ", t).strip(" .") + ("." if t.strip() and not t.strip().endswith(("?", "!", ".")) else "")
    if limit and len(t) > limit:
        cut = t[:limit]
        end_ = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
        t = cut[: end_ + 1] if end_ > limit // 3 else cut
    return t


def strip_wake(text: str, first: bool = False, score: float = 0.0) -> str:
    """Quita el nombre al inicio: "Hey Odelan, ¿qué hora es?" → "¿qué hora es?".

    first: es lo que se grabó al activarlo. Puede traer un pedazo de lo que decías ANTES del nombre, que no iba
    para Odelan: eso se descarta."""
    if first and (m := wake.find(text, score)):
        text = text[m.end():].lstrip(" ,.;:!¡")
    return wake.LEADING_RE.sub("", text, count=1).strip()


QUIET_WORDS = {"para", "basta", "silencio", "ya", "alto", "stop", "calla", "espera", "odelan", "hey", "ok", "okey"}


def is_stop(text: str) -> bool:
    words = re.findall(r"\w+", text.lower())
    if words and all(w in QUIET_WORDS for w in words) and any(w not in {"odelan", "hey", "ok", "okey"} for w in words):
        return True  # "para", "ya basta", "silencio"… (solo si es TODO lo que dijo)
    return len(re.findall(r"\w+", text)) <= 5 and bool(STOP_RE.search(text))


STRONG_CONNECTORS = {"y", "de", "del", "a", "al", "en", "con", "por", "para", "sobre", "que", "el", "la", "los",
                     "las", "un", "una", "mi", "tu", "su", "pero", "porque", "como"}


def is_incomplete(text: str) -> bool:
    """¿La frase parece cortada? (termina en "…", en coma, o en una palabra que pide continuación)."""
    t = text.strip()
    if not t:
        return False
    if t.endswith(("...", "…", ",", ";", ":")):
        return True
    words = re.findall(r"\w+", t.lower())
    if not words or t.endswith(("?", "!")):
        return False
    last = words[-1]
    # Whisper a veces pone punto aunque la frase esté cortada: ahí solo cuentan los conectores claros.
    return last in STRONG_CONNECTORS if t.endswith(".") else last in INCOMPLETE_END


def reply_to_approval(text: str) -> bool | None:
    """True = sí, False = no, None = no se entendió (silencio, ruido o algo como "Telegram." o "¡Suscríbete!")."""
    words = re.findall(r"\w+", text.lower())
    if not words:
        return None
    if any(w in NO_WORDS for w in words[:4]):
        return False
    if words[0] in YES or "autorizo" in words:
        return True
    return None


def is_yes(text: str) -> bool:
    return reply_to_approval(text) is True


# ------------------------------------------------------------------ motor de voz
class VoiceEngine:
    def __init__(self, window=None) -> None:
        self.window = window
        self.loop: asyncio.AbstractEventLoop | None = None
        self.frames: asyncio.Queue | None = None
        self.events: asyncio.Queue | None = None
        self.ws = None
        import threading as _th

        self.noise_floor = 100.0
        self._stop = _th.Event()
        self._player = None
        self._say_proc = None
        self.interrupted = False
        self._buf = ""
        self._spoke = False
        self._early: asyncio.Future | None = None
        self.conv_id = CONV_PREFIX
        self.wake_frames: list[np.ndarray] = []  # audio del nombre (y lo que siguió)
        self.wake_score = 0.0
        self._gate = ""
        self._checks: list[float] = []  # cuándo fueron las revisiones del último minuto
        self._own_name_until = 0.0  # hasta cuándo puede estar sonando su propio nombre
        self._hide_task: asyncio.Task | None = None

        from openwakeword.vad import VAD

        self.detector = wake.Detector()
        self.vad = VAD()
        self.whisper = self._load_whisper()
        self.kokoro = self._load_kokoro()
        self._prepare_acks()

    @staticmethod
    def _load_kokoro():
        if TTS_ENGINE != "kokoro":
            return None
        try:
            import httpx
            from kokoro_onnx import Kokoro

            TTS_DIR.mkdir(parents=True, exist_ok=True)
            for name, url in KOKORO_FILES.items():
                path = TTS_DIR / name
                if not path.exists():
                    log.info("Descargando %s…", name)
                    with httpx.stream("GET", url, follow_redirects=True, timeout=300) as r:
                        r.raise_for_status()
                        tmp = path.with_suffix(".part")
                        with tmp.open("wb") as f:
                            for chunk in r.iter_bytes():
                                f.write(chunk)
                        tmp.rename(path)
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = CPU_THREADS
            opts.inter_op_num_threads = 1
            session = ort.InferenceSession(str(TTS_DIR / "kokoro-v1.0.int8.onnx"), sess_options=opts,
                                           providers=["CPUExecutionProvider"])
            k = Kokoro.from_session(session, str(TTS_DIR / "voices-v1.0.bin"))
            k.create("Listo.", voice=KOKORO_VOICE, speed=KOKORO_SPEED, lang="es")  # calentar
            log.info("Voz neuronal lista (Kokoro %s)", KOKORO_VOICE)
            return k
        except Exception:  # noqa: BLE001
            log.exception("No se pudo cargar Kokoro; usaré la voz de macOS")
            return None

    @staticmethod
    def _load_whisper():
        from faster_whisper import WhisperModel

        try:
            return WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8", cpu_threads=CPU_THREADS)
        except Exception as e:  # noqa: BLE001
            log.warning("Whisper int8 falló (%s), usando float32", e)
            return WhisperModel(WHISPER_MODEL, device="cpu", compute_type="float32", cpu_threads=CPU_THREADS)

    # ---------- ventana del orbe ----------
    def show(self) -> None:
        if self._hide_task:
            self._hide_task.cancel()
            self._hide_task = None
        if self.window:
            self.window.show()

    def hide_later(self, delay: float = 1.5) -> None:
        async def _hide():
            await asyncio.sleep(delay)
            if self.window:
                self.window.hide()

        self._hide_task = asyncio.ensure_future(_hide())

    # ---------- conexión con el servidor ----------
    async def connect(self) -> None:
        import websockets

        while True:
            try:
                self.ws = await websockets.connect(f"ws://{SERVER}/ws", origin=ORIGIN, max_size=None)
                asyncio.ensure_future(self._reader(self.ws))
                log.info("Conectado al servidor de Odelan")
                return
            except OSError:
                log.warning("El servidor de Odelan no responde en %s; reintentando…", SERVER)
                await asyncio.sleep(2)

    async def _reader(self, ws) -> None:
        try:
            async for raw in ws:
                ev = json.loads(raw)
                kind = ev.get("type")
                if kind == "voice_stop":
                    self.stop_speaking("botón Callar / clic en el orbe")
                elif kind == "approval_resolved":
                    self.answered.add(ev.get("id"))
                    if ev.get("conv_id") == self.conv_id:
                        await self.events.put(ev)
                elif kind == "approval_request" and str(ev.get("conv_id", "")).startswith(CONV_PREFIX + "-") \
                        and ev.get("conv_id") != self.conv_id:
                    # Quedó de una activación anterior (p. ej. la voz se reinició): preguntarla aparte.
                    await self.leftover.put(ev)
                elif ev.get("type") == "notify":
                    await self.notices.put(ev)
                elif ev.get("conv_id") == self.conv_id:
                    await self.events.put(ev)
        except Exception:  # noqa: BLE001
            pass

    async def send(self, obj: dict) -> None:
        for _ in range(2):
            try:
                await self.ws.send(json.dumps(obj))
                return
            except Exception:  # noqa: BLE001
                await self.connect()

    async def state(self, state: str, text: str = "") -> None:
        await self.send({"type": "voice_state", "state": state, "text": text})

    # ---------- audio ----------
    def _on_audio(self, indata, _frames, _time, status) -> None:
        if status:
            log.debug("audio: %s", status)
        frame = indata[:, 0].copy()
        if frame.any():
            self._last_sound = time.monotonic()
        self.loop.call_soon_threadsafe(self._push, frame)

    def _push(self, frame: np.ndarray) -> None:
        if self.frames.qsize() > 400:  # ~30 s de atraso: tira lo viejo
            self.frames.get_nowait()
        self.frames.put_nowait(frame)

    def flush(self) -> None:
        while not self.frames.empty():
            self.frames.get_nowait()

    def _worth_checking(self, ring: list[np.ndarray], score: float) -> bool:
        """Antes de usar Whisper: ¿alguien habla, con volumen suficiente, y quedan revisiones este minuto?"""
        last = ring[-wake.WINDOW:]
        loud = max(float(np.sqrt(np.mean(f.astype(np.float32) ** 2))) for f in last)
        if loud < max(0.6 * MIC_THRESHOLD, 2 * self.noise_floor):
            return False
        now = time.monotonic()
        self._checks = [t for t in self._checks if now - t < 60]
        if len(self._checks) >= (CHECKS_PER_MIN if score >= CLEAR else CHECKS_PER_MIN // 2):
            return False
        voice = self._speech(last)
        if voice < VOICE_MIN:
            return False
        self._gate = f"volumen {loud:.0f}, voz {voice:.2f}"
        self._checks.append(now)
        return True

    def _speech(self, frames: list[np.ndarray]) -> float:
        """De 0 a 1: qué tan seguro es que hay voz humana (el segundo valor más alto, para que un golpe no cuente)."""
        self.vad.reset_states()
        audio = np.concatenate(frames)
        scores = sorted(float(self.vad.predict(audio[i:i + 480], frame_size=480)) for i in range(0, len(audio) - 479, 480))
        return scores[-2] if len(scores) > 1 else 0.0

    async def _confirm_name(self, ring: list[np.ndarray], score: float) -> bool:
        """Whisper revisa los últimos 2 s: ¿de verdad dijeron "Odelan"? Agrega a ring el final de la palabra."""
        for _ in range(4):  # 0.3 s más
            ring.append(await self.frames.get())
        del ring[:-25]
        audio = np.concatenate(ring).astype(np.float32) / 32768.0
        t0 = time.monotonic()
        text = await asyncio.to_thread(self.transcribe_short, audio)
        if wake.heard(text, score):
            self.wake_score = score
            log.info("Nombre confirmado (%.2f, %.1f s)", score, time.monotonic() - t0)
            self.wake_frames = ring[-20:]
            return True
        # No se anota lo que se oyó: puede ser una plática que no era para Odelan.
        log.info("Falsa alarma descartada (%.2f, %.1f s; %s)", score, time.monotonic() - t0, self._gate)
        return False

    async def wait_wake(self) -> None:
        self.flush()
        self.detector.reset()
        ring: list[np.ndarray] = []  # últimos 2 s de audio
        pause = checks = skipped = n = 0
        while True:
            frame = await self.frames.get()
            n, pause = n + 1, pause - 1
            self._check_mic(frame)
            ring = (ring + [frame])[-25:]
            rms = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))
            score = self.detector.predict(frame)
            if score < 0.05 and rms < MIC_THRESHOLD:
                self.noise_floor = 0.97 * self.noise_floor + 0.03 * rms
            # La pausa se cuenta en audio, no en reloj: lo que digas mientras Whisper revisa también se escucha.
            if score >= NAME_THRESHOLD and pause <= 0 and not self._worth_checking(ring, score):
                skipped, pause = skipped + 1, NAME_PAUSE
            elif score >= NAME_THRESHOLD and pause <= 0:
                checks += 1
                if await self._confirm_name(ring, score):
                    return
                for extra in ring[-4:]:
                    self.detector.predict(extra)  # que el detector no se salte ese audio
                pause = NAME_PAUSE
            if n % 7500 == 0:  # cada 10 minutos
                if checks or skipped:
                    log.info("Últimos 10 min: %d revisiones y %d descartadas sin Whisper", checks, skipped)
                checks = skipped = 0

    def _check_mic(self, frame: np.ndarray) -> None:
        """macOS entrega silencio absoluto (sin error) cuando no hay permiso de micrófono."""
        if getattr(self, "_mic_ok", False):
            return
        self._mic_frames = getattr(self, "_mic_frames", 0) + 1
        if np.any(frame != 0):
            self._mic_ok = True
            log.info("Micrófono OK: recibiendo audio")
        elif self._mic_frames == 40:  # ~3 s de ceros
            log.error(
                "El micrófono solo entrega silencio. Revisa: 1) que no esté silenciado (en algunas diademas pasa al "
                "subir el brazo del micrófono); 2) Ajustes del Sistema → Sonido → Entrada: el dispositivo y su volumen; "
                "3) Privacidad y seguridad → Micrófono: el permiso de la app. Odelan lo vuelve a intentar solo."
            )

    async def record(self, start_timeout: float = 6.0, max_len: float = MAX_UTTERANCE_S, silence_end: float = SILENCE_END_S,
                     flush: bool = True, initial: list[np.ndarray] | None = None):
        """Graba hasta que dejes de hablar. Devuelve audio float32 o None si no dijiste nada."""
        if flush:
            self.flush()
        threshold = max(MIC_THRESHOLD, 2.5 * self.noise_floor)
        pre: list[np.ndarray] = []
        chunks: list[np.ndarray] = list(initial or [])
        started, silent, t0 = bool(chunks), 0.0, time.monotonic()
        self._early = None
        early: asyncio.Future | None = None  # transcripción adelantada de lo dicho hasta esta pausa
        running: asyncio.Future | None = None
        while True:
            try:
                frame = await asyncio.wait_for(self.frames.get(), timeout=1.0)
            except asyncio.TimeoutError:
                return None
            rms = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))
            if not started:
                pre = (pre + [frame])[-5:]
                if rms > threshold:
                    started = True
                    chunks.extend(pre)
                elif time.monotonic() - t0 > start_timeout:
                    return None
            else:
                chunks.append(frame)
                if rms < threshold:
                    silent += FRAME_S
                else:
                    silent, early = 0.0, None  # siguió hablando: lo adelantado ya no sirve
                if early is None and EARLY_TRANSCRIBE_S <= silent < silence_end and (running is None or running.done()):
                    so_far = np.concatenate(chunks).astype(np.float32) / 32768.0
                    early = running = asyncio.ensure_future(asyncio.to_thread(self.transcribe, so_far))
                if silent >= silence_end:
                    self._early = early
                    log.info("Fin de tu frase: %.1f s de silencio (duración %.0f s)", silent, len(chunks) * FRAME_S)
                    break
                if len(chunks) * FRAME_S >= max_len:
                    log.warning("Fin de tu frase: llegó al máximo de %.0f s (JARVIS_MAX_UTTERANCE_S)", max_len)
                    break
        return np.concatenate(chunks).astype(np.float32) / 32768.0

    def transcribe_short(self, audio: np.ndarray) -> str:
        """Transcripción rápida de ~2 s para confirmar la palabra de activación."""
        segments, _ = self.whisper.transcribe(
            audio, language="es", beam_size=1, vad_filter=False, without_timestamps=True,
            initial_prompt=wake.PROMPT, condition_on_previous_text=False,
            temperature=0.0, max_new_tokens=20,  # un solo intento: reintentar gastaba hasta 3 veces más y no ayudaba
        )
        return " ".join(seg.text.strip() for seg in segments).strip()

    def transcribe(self, audio: np.ndarray) -> str:
        segments, _ = self.whisper.transcribe(
            audio, language="es", beam_size=1, vad_filter=True, initial_prompt=WHISPER_PROMPT + " Correo, Gmail, calendario, agenda, Chrome, navegador, borrador, investigar, recordatorio. Red neuronal, red neuronal convolucional, CNN, inteligencia artificial, proyecto, algoritmo, Python."
        )
        return " ".join(s.text.strip() for s in segments).strip()

    async def listen_text(self, start_timeout: float = 6.0, flush: bool = True,
                          initial: list[np.ndarray] | None = None) -> str:
        await self.state("listening")
        audio = await self.record(start_timeout=start_timeout, flush=flush, initial=initial)
        if audio is None:
            return ""
        await self.state("thinking", "Transcribiendo…")
        early, self._early = self._early, None
        text = await early if early is not None else await asyncio.to_thread(self.transcribe, audio)
        # Pausa para pensar: si la frase quedó a medias, seguir escuchando y unir lo que diga después.
        for _ in range(3):
            if not is_incomplete(text) or is_stop(strip_wake(text)):  # "para" es una orden, no una frase a medias
                break
            log.info("Frase a medias (%r): sigo escuchando…", text)
            await self.state("listening", text)
            more = await self.record(start_timeout=THINKING_PAUSE_S, flush=False)
            if more is None:
                break
            audio = np.concatenate([audio, more])
            await self.state("thinking", "Transcribiendo…")
            before, text = text, await asyncio.to_thread(self.transcribe, audio)
            if text == before:  # solo era ruido: no seguir esperando
                break
        return text

    async def speak(self, text: str, state: str = "speaking") -> bool:
        """Dice el texto completo. Devuelve True si el usuario lo interrumpió (dijo "Odelan", clic o botón)."""
        text = for_speech(text)
        if not text:
            return False
        await self.state(state, text)
        self._stop.clear()
        self.interrupted = False
        watcher = asyncio.ensure_future(self._watch_interrupt())
        try:
            if self.kokoro is not None:
                await self._speak_kokoro(text)
            else:
                await self._speak_macos(text)
        except Exception:  # noqa: BLE001 - si la voz neuronal falla, usar la de macOS
            log.exception("Falló la voz neuronal; usando la de macOS")
            if not self._stop.is_set():
                await self._speak_macos(text)
        finally:
            watcher.cancel()
        if not self.interrupted:
            self.flush()  # no escucharse a sí mismo
        return self.interrupted

    def stop_speaking(self, reason: str = "") -> None:
        """Calla a Odelan al instante (corta el audio en curso y las frases pendientes)."""
        if reason:
            log.info("Interrumpido: %s", reason)
        self.interrupted = True
        self._stop.set()
        for proc in (self._player, self._say_proc):
            try:
                if proc is not None and proc.returncode is None:
                    proc.terminate()
            except Exception:  # noqa: BLE001
                pass

    def _saying(self, text: str, seconds: float) -> None:
        """Si la frase que va a sonar trae su nombre, no debe interrumpirse a sí mismo al oírse."""
        if wake.heard(text):
            self._own_name_until = time.monotonic() + seconds + 2.8  # +2 s de audio guardado y el eco del cuarto

    async def _watch_interrupt(self) -> None:
        """Mientras habla, escucha solo su nombre (su propia voz también entra al micrófono)."""
        self.flush()
        self.detector.reset()
        ring: list[np.ndarray] = []
        pause = 0
        while not self._stop.is_set():
            frame = await self.frames.get()
            pause -= 1
            ring = (ring + [frame])[-25:]
            score = self.detector.predict(frame)
            if score < INTERRUPT_THRESHOLD or pause > 0 or time.monotonic() < self._own_name_until:
                continue
            if not self._worth_checking(ring, score):
                pause = NAME_PAUSE
                continue
            if await self._confirm_name(ring, score):
                if time.monotonic() < self._own_name_until:  # empezó a decir su nombre mientras se revisaba
                    continue
                self.stop_speaking("dijiste su nombre mientras hablaba")
                return
            for extra in ring[-4:]:
                self.detector.predict(extra)
            pause = 25

    async def _speak_macos(self, text: str) -> None:
        if self._stop.is_set():
            return
        self._saying(text, 2 + len(text) / 10)
        self._say_proc = await asyncio.create_subprocess_exec("say", "-v", VOICE, "-r", VOICE_RATE, text)
        code = await self._say_proc.wait()
        if code not in (0, -15) and not self._stop.is_set():  # voz no instalada → voz por defecto
            self._say_proc = await asyncio.create_subprocess_exec("say", text)
            await self._say_proc.wait()
        self._say_proc = None

    def _synth(self, sentence: str):
        return self.kokoro.create(sentence, voice=KOKORO_VOICE, speed=KOKORO_SPEED, lang="es")

    def _send_levels(self, levels: list[float], pos_ms: float = 0.0) -> None:
        """Le manda al personaje el volumen de la frase (para mover la boca). Se llama desde el hilo del audio."""
        if self.loop is None or self.ws is None:
            return
        msg = {"type": "voice_levels", "levels": levels, "step": LEVEL_STEP_MS, "pos": round(pos_ms)}
        asyncio.run_coroutine_threadsafe(self.send(msg), self.loop)

    def _play(self, samples, sr: int) -> None:
        """Reproduce una frase y mueve la boca del personaje. Se puede cortar a la mitad con stop_speaking().

        Usa NSSound (macOS): casi no deja silencio entre frases y dice en qué punto va el audio. Como afplay,
        usa la salida de audio del momento. Si no suena (p. ej. tras dormir la Mac), se usa afplay."""
        import tempfile
        import wave

        if self._stop.is_set():
            return
        audio = np.clip(np.asarray(samples, dtype=np.float32).reshape(-1), -1, 1)
        if not audio.size:
            return
        levels = mouth_levels(audio, int(sr))
        with tempfile.NamedTemporaryFile(suffix=".wav", dir=TTS_DIR, delete=False) as tmp:
            path = tmp.name
        try:
            with wave.open(path, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(int(sr))
                w.writeframes((audio * 32767).astype(np.int16).tobytes())
            if not self._play_native(path, audio.size / sr, levels) and not self._stop.is_set():
                self._play_afplay(path, levels)
        finally:
            if self._stop.is_set():
                self._send_levels([])  # lo callaron: cerrar la boca
            os.unlink(path)

    def _play_native(self, path: str, duration: float, levels: list[float]) -> bool:
        """Devuelve False si el audio no llegó a sonar (para intentar con afplay)."""
        try:
            import objc
            from AppKit import NSSound
        except ImportError:
            return False
        with objc.autorelease_pool():
            sound = NSSound.alloc().initWithContentsOfFile_byReference_(path, False)
            if sound is None or not sound.play():
                return False
            begin, started = time.monotonic(), False
            try:
                while sound.isPlaying() and not self._stop.is_set():
                    elapsed = time.monotonic() - begin
                    if not started:
                        pos = sound.currentTime()
                        if pos > 0:
                            started = True
                            self._send_levels(levels, pos * 1000)
                        elif elapsed > 1.5:
                            log.warning("NSSound no empezó a sonar; uso afplay")
                            return False
                    elif elapsed > duration + 1.5:
                        break  # ya sonó completo, pero macOS no avisó que terminó
                    time.sleep(0.01)
            finally:
                sound.stop()
        return True

    def _play_afplay(self, path: str, levels: list[float]) -> None:
        import subprocess

        self._player = subprocess.Popen(["afplay", path])
        self._send_levels(levels, -AFPLAY_DELAY_MS)
        try:
            self._player.wait(timeout=180)
        except subprocess.TimeoutExpired:
            self._player.kill()
        finally:
            self._player = None

    async def _speak_kokoro(self, text: str) -> None:
        """Frase por frase: mientras suena una, ya se está generando la siguiente."""
        sentences = [s for s in re.split(r"(?<=[.!?¿¡;:])\s+", text) if s.strip()] or [text]
        pending = asyncio.ensure_future(asyncio.to_thread(self._synth, sentences[0]))
        for i in range(len(sentences)):
            samples, sr = await pending
            if self._stop.is_set():
                return
            if i + 1 < len(sentences):
                pending = asyncio.ensure_future(asyncio.to_thread(self._synth, sentences[i + 1]))
            self._saying(sentences[i], len(samples) / sr)
            await asyncio.to_thread(self._play, samples, sr)
            if self._stop.is_set():
                return

    ACKS = ("¿Sí, señor?", "Dígame, señor.", "A sus órdenes.")

    def _prepare_acks(self) -> None:
        """Pregenera las respuestas cortas para que suenen sin ningún retraso."""
        self._acks = []
        if self.kokoro is None:
            return
        for text in self.ACKS:
            try:
                self._acks.append((text, *self._synth(text)))
            except Exception:  # noqa: BLE001
                log.exception("No pude pregenerar %r", text)

    async def ack(self) -> None:
        import random

        if getattr(self, "_acks", None):
            text, samples, sr = random.choice(self._acks)
            await self.state("speaking", text)
            self._stop.clear()
            await asyncio.to_thread(self._play, samples, sr)
        else:
            await self._speak_macos(random.choice(self.ACKS))
        self.flush()

    async def chime(self) -> None:
        proc = await asyncio.create_subprocess_exec("afplay", CHIME)
        await proc.wait()

    # ---------- conversación ----------
    # ---------- respuesta en streaming: hablar mientras el modelo sigue escribiendo ----------
    def _pop_sentences(self, final: bool = False) -> list[str]:
        """Saca del búfer las frases ya completas (listas para decir). Con final=True, saca todo."""
        text = self._buf
        rest = ""
        if not final and text.count("```") % 2 == 1:  # bloque de código aún abierto: esperar a que cierre
            cut = text.rfind("```")
            text, rest = text[:cut], text[cut:]
        text = re.sub(r"```.*?```", " El código se lo dejé escrito en el panel. ", text, flags=re.DOTALL)
        out: list[str] = []
        if not self._spoke and not final:
            # Lo primero que dice: basta una frase corta o hasta una coma, para empezar a hablar cuanto antes.
            first = re.match(r"\s*(?:.{8,}?[.!?…]|.{28,}?[,;:])(?=\s)", text)
            if first:
                opening = re.sub(r"([,;:])\.$", r"\1", for_speech(first.group()))
                if opening:
                    out.append(opening)
                    self._spoke = True
                    text = text[first.end():]
        ready = len(out)
        parts = re.split(r"(?<=[.!?…])\s+|\n+", text)
        if not final:
            rest = parts.pop() + rest  # el último trozo puede estar a medias
        acc = ""
        for part in parts:
            part = part.strip()
            if not part:
                continue
            acc = f"{acc} {part}".strip()
            if len(acc) >= 40:  # juntar frases muy cortas: suena más natural
                out.append(acc)
                acc = ""
        if acc:
            if final:
                out.append(acc)
            else:
                rest = acc + " " + rest
        self._buf = rest
        return out[:ready] + [t for t in (for_speech(x) for x in out[ready:]) if t]

    async def _next_sentence(self, q: asyncio.Queue):
        while True:
            try:
                return await asyncio.wait_for(q.get(), timeout=0.2)
            except asyncio.TimeoutError:
                if self._stop.is_set():
                    return None

    async def speak_stream(self, q: asyncio.Queue) -> bool:
        """Dice las frases conforme llegan a la cola (None = fin). Devuelve True si lo interrumpieron."""
        self._stop.clear()
        self.interrupted = False
        watcher = asyncio.ensure_future(self._watch_interrupt())
        try:
            current = await self._next_sentence(q)
            if self.kokoro is None:
                while current is not None and not self._stop.is_set():
                    await self.state("speaking", current)
                    await self._speak_macos(current)
                    current = await self._next_sentence(q)
                return self.interrupted
            pending = asyncio.ensure_future(asyncio.to_thread(self._synth, current)) if current else None
            while pending is not None:
                samples, sr = await pending
                if self._stop.is_set():
                    break
                await self.state("speaking", current)
                self._saying(current, len(samples) / sr)
                playing = asyncio.ensure_future(asyncio.to_thread(self._play, samples, sr))
                current = await self._next_sentence(q)  # mientras suena, llega/genera la siguiente
                pending = (asyncio.ensure_future(asyncio.to_thread(self._synth, current))
                           if current is not None and not self._stop.is_set() else None)
                await playing
        except Exception:  # noqa: BLE001
            log.exception("Falló la voz en streaming")
        finally:
            watcher.cancel()
        if not self.interrupted:
            self.flush()
        return self.interrupted

    async def handle_request(self, text: str) -> None:
        while not self.events.empty():
            self.events.get_nowait()
        await self.state("thinking", f"«{text}»")
        await self.send({"type": "chat", "text": text, "conv_id": self.conv_id})
        self._buf, self._spoke = "", False
        q: asyncio.Queue | None = None
        speaker: asyncio.Future | None = None

        async def finish_speaker() -> bool:
            nonlocal q, speaker
            if q is None:
                return False
            for sentence in self._pop_sentences(final=True):
                q.put_nowait(sentence)
            q.put_nowait(None)
            interrupted = await speaker
            q, speaker = None, None
            return interrupted

        while True:
            try:
                ev = await asyncio.wait_for(self.events.get(), timeout=600)
            except asyncio.TimeoutError:
                await finish_speaker()
                await self.speak("La tarea está tardando demasiado; le aviso en el panel cuando termine.")
                return
            kind = ev.get("type")
            if kind == "assistant_delta":
                if q is None:
                    q = asyncio.Queue()
                    speaker = asyncio.ensure_future(self.speak_stream(q))
                self._buf += ev.get("text", "")
                for sentence in self._pop_sentences():
                    q.put_nowait(sentence)
                if speaker.done() and self.interrupted:
                    return  # lo interrumpiste: deja de decir esta respuesta
            elif kind == "status":
                if q is None:
                    await self.state("thinking", ev.get("text", ""))
            elif kind == "tool_call":
                if await finish_speaker():  # termina de decir lo previo ("Voy a revisar…")
                    return
                await self.state("thinking", ev.get("summary", "")[:120])
            elif kind == "approval_request":
                if await finish_speaker():
                    return
                await self.ask_approval(ev)
            elif kind == "assistant":
                if q is None:  # no llegó en streaming: decirla completa
                    await self.speak(ev.get("text", ""))
                else:
                    await finish_speaker()
                return
            elif kind == "error":
                await finish_speaker()
                await self.speak("Hubo un error, señor. Los detalles están en el panel.")
                return

    async def ask_approval(self, ev: dict) -> None:
        if ev.get("review"):  # hay que ver completo lo que saldría a internet: en voz alta se recortaría
            await self.speak("Ya leí información privada, así que necesito que revise lo que saldría a internet. "
                             "Autorícelo en el panel o en Telegram.", state="waiting")
            await self.state("waiting", "Revisa la autorización en el panel o en Telegram")
            return
        summary = ev.get("summary", "")[:220]
        await self.speak(f"Necesito su autorización. {for_speech(summary, 220)}. ¿Autoriza?", state="waiting")
        approved = None
        for attempt in range(2):  # si no se entiende, se pregunta UNA vez más; nunca se toma como "sí"
            if attempt:
                await self.speak("No le entendí. ¿Sí o no?", state="waiting")
            await self.state("waiting", summary)
            answer = await self.listen_text(start_timeout=8.0)
            approved = reply_to_approval(answer)
            log.info("Autorización por voz: %r → %s", answer, {True: "sí", False: "no", None: "no se entendió"}[approved])
            if approved is not None or ev.get("id") in self.answered:
                break
        if ev.get("id") in self.answered:  # ya respondió en el panel o en Telegram
            await self.state("thinking", "Trabajando…")
            return
        await self.send({"type": "approve", "id": ev["id"], "approved": bool(approved)})
        if approved is None:
            await self.speak("Tampoco le entendí, así que no lo haré. Si quiere, pídamelo otra vez.")
        else:
            await self.speak("Autorizado." if approved else "Entendido, no lo haré.")
        await self.state("thinking", "Trabajando…")

    async def _leftover_asker(self) -> None:
        """Autorizaciones de una activación anterior que nadie contestó (p. ej. tras reiniciarse la voz)."""
        while True:
            ev = await self.leftover.get()
            async with self.busy:
                if ev.get("id") in self.answered:
                    continue
                try:
                    self.show()
                    await self.chime()
                    await self.speak("Quedó pendiente una autorización; el resultado lo verá en el panel.", state="waiting")
                    await self.ask_approval(ev)
                except Exception:  # noqa: BLE001
                    log.exception("No pude preguntar la autorización pendiente")
                finally:
                    await self.state("idle")
                    self.hide_later()
                    self.detector.reset()

    async def _announcer(self) -> None:
        """Dice en voz alta los recordatorios y el resumen de la mañana cuando llegan."""
        while True:
            ev = await self.notices.get()
            async with self.busy:
                try:
                    self.show()
                    await self.chime()
                    interrupted = await self.speak(ev.get("text", ""))
                    log.info("Aviso dicho en voz alta: %s%s", ev.get("title", ""), " (interrumpido)" if interrupted else "")
                    if interrupted:
                        await self.session()  # lo interrumpiste diciendo su nombre: escuchar tu petición
                except Exception:  # noqa: BLE001
                    log.exception("No pude decir el aviso")
                finally:
                    await self.state("idle")
                    self.hide_later()
                    self.detector.reset()

    async def session(self) -> None:
        """Una activación: escucha, responde, y deja unos segundos para seguir sin repetir su nombre."""
        self.conv_id = f"{CONV_PREFIX}-{time.strftime('%Y%m%d-%H%M%S')}"
        self.show()
        await self.send({"type": "voice_wake"})
        await self.state("listening", "Le escucho…")
        # El "tink" suena sin esperar: puedes decir "Odelan, ¿qué hora es?" de corrido.
        await asyncio.create_subprocess_exec("afplay", "-v", "0.35", CHIME)
        deadline, first = time.monotonic() + 7.0, True
        while (remaining := deadline - time.monotonic()) > 0:
            # La primera grabación arranca desde su nombre: así no se pierde nada de lo que dijiste de corrido.
            heard = await self.listen_text(
                start_timeout=remaining, flush=not first, initial=self.wake_frames if first else None
            )
            at_wake, first = first, False
            if not heard:
                # Solo ruido (p. ej. el propio "tink"): seguir escuchando hasta que se acabe el tiempo.
                continue
            text = strip_wake(heard, first=at_wake, score=self.wake_score)
            log.info("Usted: %s", text or "(solo su nombre)")
            if is_stop(text):
                await self.speak("A sus órdenes, señor.")
                break
            if len(re.findall(r"\w+", text)) == 0:
                # Solo dijo su nombre y se quedó esperando: contestar al instante y seguir escuchando.
                await self.ack()
                await self.state("listening", "Le escucho…")
                deadline = time.monotonic() + 8.0
                continue
            await self.handle_request(text)
            if self.interrupted:
                # Lo interrumpiste diciendo su nombre: escuchar lo que digas ahora (desde ahí).
                self.interrupted = False
                first = True
                await self.state("listening", "Le escucho…")
                deadline = time.monotonic() + 8.0
                continue
            deadline = time.monotonic() + FOLLOW_UP_S
        await self.state("idle")
        self.hide_later()

    async def _listen_loop(self) -> None:
        while True:
            await self.wait_wake()
            try:
                async with self.busy:
                    await self.session()
            except Exception:  # noqa: BLE001
                log.exception("Error en la sesión de voz")
                await self.state("idle")
                self.hide_later(0)

    async def _mic_watchdog(self) -> None:
        """Termina si el micrófono deja de mandar audio real (p. ej. al dormir/despertar la Mac)."""
        while True:
            await asyncio.sleep(2)
            if not self.busy.locked() and time.monotonic() - self._last_sound > 6:
                return

    async def main(self) -> None:
        import sounddevice as sd

        self.loop = asyncio.get_running_loop()
        self.frames = asyncio.Queue()
        self.events = asyncio.Queue()
        self.notices = asyncio.Queue()
        self.busy = asyncio.Lock()  # una sola cosa a la vez: conversación o aviso
        self.leftover = asyncio.Queue()
        self.answered: set[str] = set()
        await self.connect()
        asyncio.ensure_future(self._announcer())
        asyncio.ensure_future(self._leftover_asker())
        last_warning = 0.0
        while True:
            self._last_sound = time.monotonic()
            try:
                stream = sd.InputStream(samplerate=SR, channels=1, dtype="int16", blocksize=FRAME,
                                        callback=self._on_audio)
                stream.start()
            except Exception as e:  # noqa: BLE001 - audio no disponible (Mac dormida, sin permiso…)
                log.warning("No pude abrir el micrófono (%s); reintento en 5 s", e)
                await asyncio.sleep(5)
                sd._terminate()
                sd._initialize()
                continue
            log.info('Escuchando… diga "Odelan"')
            listen = asyncio.ensure_future(self._listen_loop())
            dog = asyncio.ensure_future(self._mic_watchdog())
            await asyncio.wait({listen, dog}, return_when=asyncio.FIRST_COMPLETED)
            listen.cancel()
            dog.cancel()
            stream.stop()
            stream.close()
            if time.monotonic() - last_warning > 60:
                log.warning("El micrófono dejó de mandar audio (¿la Mac se durmió?). Lo vuelvo a abrir…")
                last_warning = time.monotonic()
            sd._terminate()  # reinicia PortAudio para tomar los dispositivos de audio actuales
            sd._initialize()
            await asyncio.sleep(3)


def calibrate(seconds: int = 40) -> None:
    """Muestra en vivo el volumen del micrófono y qué tan seguro está el detector de oír "Odelan". No graba nada."""
    import sounddevice as sd

    detector = wake.Detector()
    print(f'\nDiga "Odelan" y "Hey Odelan" varias veces, normal, fuerte y despacio, durante {seconds} s. (Ctrl+C para salir)')
    print(f"Umbral actual: {NAME_THRESHOLD}  ·  volumen mínimo de voz: {MIC_THRESHOLD}\n")
    best_all = 0.0
    with sd.InputStream(samplerate=SR, channels=1, dtype="int16", blocksize=FRAME) as stream:
        for _ in range(int(seconds / 0.4)):
            best, vol = 0.0, 0.0
            for _ in range(5):  # 5 × 80 ms
                frame, _ = stream.read(FRAME)
                frame = frame[:, 0]
                vol = max(vol, float(np.sqrt(np.mean(frame.astype(np.float32) ** 2))))
                best = max(best, detector.predict(frame))
            best_all = max(best_all, best)
            mark = "  ◀ Whisper lo revisaría" if best >= NAME_THRESHOLD else ""
            print(f"volumen {int(vol):>6}  {'▮' * min(int(vol / 150), 20):<20} │ odelan {best:4.2f} {'█' * int(best * 20):<20}{mark}")
    print(f"\nPuntuación máxima: {best_all:.2f}.", end=" ")
    if best_all >= NAME_THRESHOLD:
        print("El detector sí lo nota con el umbral actual.")
    elif best_all >= 0.15:
        print(f"Sugerencia: pon JARVIS_NAME_THRESHOLD={round(best_all * 0.7, 2)} en ~/jarvis/.env")
    else:
        print("Casi no lo reconoce: acérquese al micrófono y revise el volumen de entrada.")


def main() -> None:
    import sys

    if "--calibrar" in sys.argv:
        calibrate()
        return
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "httpx2", "huggingface_hub", "faster_whisper"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    logging.getLogger("phonemizer").setLevel(logging.ERROR)
    import webview

    for leftover in TTS_DIR.glob("tmp*.wav"):  # frases que quedaron si la voz se reinició mientras hablaba
        leftover.unlink(missing_ok=True)

    screen = webview.screens[0]
    # Con personaje, la ventana es más alta para que el texto quede debajo y no lo tape.
    w, h = 300, 360 if settings.avatar == "esfera" else 470
    window = webview.create_window(
        "Odelan",
        f"http://{SERVER}/orb",
        width=w,
        height=h,
        x=screen.width - w - 24,
        y=40,
        frameless=True,
        on_top=True,
        transparent=True,
        hidden=True,
        focus=False,
        easy_drag=True,
        shadow=False,
    )

    def run() -> None:
        engine = VoiceEngine(window)
        asyncio.run(engine.main())

    webview.start(lambda: threading.Thread(target=run, daemon=True).start())


if __name__ == "__main__":
    main()
