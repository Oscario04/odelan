"""Entrena el detector de "Odelan" con voces sintéticas, sin internet y sin grabar a nadie.

Uso (tarda unos 30 minutos):  uv run python -m jarvis.wake_train /carpeta/temporal
Guarda el resultado en jarvis/wake_odelan.npz. La carpeta temporal se puede borrar al terminar.
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, fftconvolve, resample, resample_poly, sosfilt

from .config import settings
from .wake import MODEL, WINDOW, Detector

SR, CLIP = 16000, 48000  # recortes de 3 s
# Distintas formas de acentuarlo: no todos lo dicen igual
NAMES = ["Odelan", "Odelán", "Ódelan"]
POSITIVE = [p + n for n in NAMES for p in ("", "Hey ", "Oye ")]
# Parecidas. "O de Alan" no está: suena casi igual y enseñaría al detector a ignorar el nombre.
SIMILAR = [
    "Adelante", "Más adelante", "Adelanto", "Adelántate", "Por delante", "Delantal", "Modelan", "Modelando", "El modelo",
    "Los modelos", "Dylan", "Hey Dylan", "Hotel Andes", "El hotel", "O de la noche", "O de la", "O del", "De la", "Adela",
    "Adelina", "Yolanda", "Holanda", "Orlando", "Rolando", "Magdalena", "Todo el plan", "El plan", "Revelan", "Anhelan",
    "Vuelan", "Hablan", "Congelan", "Ordenan", "Odian", "O dejan", "Rodolfo", "Catalán", "Milán", "Adán", "Oye", "Hey",
    "Hola", "Hey Siri", "Hey Jarvis", "Oye, espera", "Oye, ¿dónde estás?", "¿Dónde están?", "Ojalá", "Ayer", "Mande",
    "Ode", "Delan", "Lan", "Hoy en la tarde", "Todavía no", "Donde la dejan", "No le den", "Son de Landa", "Ya lo verán",
]
SENTENCES = [
    "Mañana tengo clase a las ocho de la mañana.", "¿Ya mandaste el correo que te pedí?", "Vamos a comer algo, tengo mucha hambre.",
    "El proyecto se entrega la próxima semana.", "No encuentro las llaves del coche por ningún lado.", "Hay que revisar los datos otra vez.",
    "¿A qué hora empieza la película?", "Me gusta mucho la música cuando trabajo.", "El cliente quiere ver los avances el lunes.",
    "Todavía falta terminar el módulo de pagos.", "Ayer llovió toda la tarde en la ciudad.", "Abre la ventana, hace mucho calor aquí.",
    "La base de datos tardó demasiado en responder.", "¿Quién dejó la puerta abierta?", "Creo que deberíamos hablar con el equipo.",
    "El algoritmo agrupa los puntos por cercanía.", "Voy a la tienda, ¿necesitas algo?", "Se me olvidó contestar el mensaje de ayer.",
    "La junta de hoy se canceló a última hora.", "Hoy el tráfico está terrible en el centro.", "Primero instala el programa y luego reinicia.",
    "Necesito que me ayudes a preparar la clase.", "Los alumnos subieron su tarea a la plataforma.", "No sé si sea buena idea cambiarlo ahora.",
    "Pásame el cargador de la computadora, por favor.", "El examen final será dentro de dos semanas.", "¿Cuánto cuesta el plan para empresas pequeñas?",
    "La automatización falló en el segundo paso.", "Este fin de semana vamos a visitar a mis papás.", "Déjame pensarlo y te aviso más tarde.",
    "Oye, ¿ya viste el video que te mandé?", "Hey, espérame un momento, ya voy.", "Hola, buenas tardes, ¿cómo están todos?",
    "El agente contesta los mensajes de los clientes.", "Guarda los cambios antes de cerrar el archivo.", "La red neuronal aprende con muchos ejemplos.",
    "Son las tres y media, se nos hizo tarde.", "¿Dónde quieres que ponga estos libros?", "El servidor dejó de funcionar en la madrugada.",
    "Me duele la cabeza, voy a descansar un rato.", "Compré tortillas, queso, jitomate y cebolla.", "El café de esta mañana estaba muy cargado.",
    "Vamos adelante con el plan que acordamos ayer.", "Ellos modelan el problema de otra manera.", "Eso lo vemos más adelante con calma.",
    "¿Es de Adela o de la otra compañera?", "Uno de los modelos salió mejor que los demás.", "La revista es de Holanda y el libro de Milán.",
    "Claro que sí, señor. Ya revisé su calendario de hoy.", "Tiene tres correos nuevos y una reunión a las diez.",
    "Entendido. Le recordaré llamar al banco por la tarde.", "La capital de Italia es Roma.", "¿En qué más puedo ayudarle?",
    "We should meet tomorrow to review the project.", "The new model works much better than the old one.", "Can you send me the file before lunch?",
]
SAY = ["Paulina", "Mónica"] + [f"{n} (Español ({c}))" for n in ("Eddy", "Flo", "Grandma", "Grandpa", "Reed", "Rocko", "Sandy", "Shelley")
                               for c in ("México", "España")]
# Voces que NO se usan para entrenar: con ellas se mide
TEST_VOICES = {"Paulina", "Rocko (Español (México))", "Flo (Español (España))", "em_santa", "pf_dora", "im_nicola", "am_echo", "bf_emma"}


def trim(a: np.ndarray) -> np.ndarray:
    level = np.sqrt(np.convolve(a**2, np.ones(160) / 160, "same"))
    loud = np.flatnonzero(level > 0.04 * level.max()) if len(a) and level.max() > 0 else []
    return a[loud[0]: loud[-1] + 1] if len(loud) else a


class Voices:
    """Genera (y guarda en la carpeta temporal) cada frase con cada voz."""

    def __init__(self, folder: Path) -> None:
        from kokoro_onnx import Kokoro

        folder.mkdir(parents=True, exist_ok=True)
        self.folder, tts = folder, settings.data_dir / "tts"
        self.kokoro = Kokoro(str(tts / "kokoro-v1.0.int8.onnx"), str(tts / "voices-v1.0.bin"))
        self.kokoro_names = list(self.kokoro.get_voices())

    def get(self, text: str, voice: str, speed: float = 1.0) -> np.ndarray:
        key = hashlib.sha1(f"{text}|{voice}|{speed}".encode()).hexdigest()[:20]
        path = self.folder / f"{key}.npy"
        if path.exists():
            return np.load(path).astype(np.float32) / 32768
        if voice in self.kokoro_names:
            audio, _ = self.kokoro.create(text, voice=voice, speed=speed, lang="es")
            audio = resample_poly(audio, 2, 3)  # 24 → 16 kHz
        else:
            wav = self.folder / "say.wav"
            subprocess.run(["say", "-v", voice, "-r", str(int(175 * speed)), "-o", str(wav), "--data-format=LEI16@16000", text],
                           check=True, capture_output=True)
            with wave.open(str(wav)) as f:
                audio = np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float32) / 32768
        audio = np.clip(trim(np.asarray(audio, np.float32)), -1, 1)
        np.save(path, (audio * 32767).astype(np.int16))
        return audio


# ------------------------------------------------------------------ que suene como un cuarto y un micrófono de verdad
def noise(rng, n: int, babble: list[np.ndarray]) -> np.ndarray:
    kind = rng.integers(4)
    if kind == 3 and babble:  # gente hablando al fondo
        out = np.zeros(n, np.float32)
        for _ in range(int(rng.integers(1, 4))):
            b = babble[rng.integers(len(babble))]
            b = np.tile(b, n // max(1, len(b)) + 2)
            start = rng.integers(len(b) - n)
            out += b[start: start + n]
        return out
    spectrum = np.fft.rfft(rng.standard_normal(n))
    spectrum /= np.maximum(1, np.arange(len(spectrum))) ** (0, 0.5, 1)[kind % 3]  # blanco, rosa o grave (ventilador)
    return np.fft.irfft(spectrum, n).astype(np.float32)


def room(rng, a: np.ndarray, babble: list[np.ndarray], easy: bool = False) -> np.ndarray:
    if rng.random() < 0.5:  # eco
        n = int(SR * rng.uniform(0.08, 0.35))
        echo = rng.standard_normal(n) * np.exp(-6.9 * np.arange(n) / n)
        echo *= rng.uniform(0.1, 0.45) / np.sqrt(np.sum(echo**2))
        echo[0] = 1
        a = fftconvolve(a, echo)[: len(a)]
    if rng.random() < 0.35:  # diadema Bluetooth o micrófono con menos calidad
        a = sosfilt(butter(4, [rng.uniform(80, 250), rng.uniform(3400, 7000)], "band", fs=SR, output="sos"), a)
    speech = np.sqrt(np.mean(a[np.abs(a) > 0.02 * (np.abs(a).max() + 1e-9)] ** 2) + 1e-12)
    bg = noise(rng, len(a), babble)
    snr = rng.uniform(15, 35) if easy else rng.uniform(4, 35)
    a = a + bg * speech / (np.sqrt(np.mean(bg**2)) + 1e-9) / 10 ** (snr / 20)
    return (a / (np.abs(a).max() + 1e-9) * 10 ** rng.uniform(-1.4, -0.05) * 32767).astype(np.int16)


def place(rng, word: np.ndarray, others: list[np.ndarray]) -> tuple[np.ndarray, float]:
    """Pone la palabra en 3 s de audio, a veces entre otras frases. Devuelve también en qué segundo termina."""
    word = resample(word, int(len(word) / rng.uniform(0.88, 1.14)))[: int(1.9 * SR)]
    out, end = np.zeros(CLIP, np.float32), int(rng.uniform(2.0, 2.6) * SR)
    start = end - len(word)
    out[start:end] = word
    if rng.random() < 0.35:  # venías hablando
        b = others[rng.integers(len(others))]
        gap = int(rng.uniform(0.1, 0.7) * SR)
        n = min(len(b), max(0, start - gap))
        if n:
            out[start - gap - n: start - gap] += b[-n:] * rng.uniform(0.5, 1)
    if rng.random() < 0.5:  # "Odelan, ¿qué hora es?" de corrido
        b = others[rng.integers(len(others))]
        begin = end + int(rng.uniform(0.02, 0.4) * SR)
        n = min(len(b), CLIP - begin)
        if n > 0:
            out[begin: begin + n] += b[:n] * rng.uniform(0.6, 1)
    return out, end / SR


def windows(emb: np.ndarray, ends: list[float] | None, rng, per_clip: int) -> np.ndarray:
    """Ventanas de 1.28 s. Con "ends": las que terminan justo después de la palabra."""
    out = []
    for i, e in enumerate(emb):
        valid = np.arange(WINDOW - 1, len(e))
        if ends is not None:
            t = 0.08 * valid + 0.785
            valid = valid[(t >= ends[i] + 0.02) & (t <= ends[i] + 0.36)]
        for k in rng.permutation(valid)[:per_clip]:
            out.append(e[k - WINDOW + 1: k + 1])
    return np.asarray(out, np.float32)


def main() -> None:
    from openwakeword.utils import AudioFeatures
    from sklearn.neural_network import MLPClassifier

    rng = np.random.default_rng(7)
    voices = Voices(Path(sys.argv[1]))
    train = [v for v in voices.kokoro_names + SAY if v not in TEST_VOICES]
    say = set(SAY)

    def collect(texts, n_kokoro, n_say):
        clips = []
        for v in train:
            n = n_say if v in say else n_kokoro
            for t in rng.permutation(texts)[:n]:
                clips.append(voices.get(str(t), v, float(rng.choice([0.85, 1.0, 1.2]))))
        return [c for c in clips if len(c) > 0.12 * SR]

    positive = collect(POSITIVE * 3, 10, 24)
    print("nombre:", len(positive), flush=True)
    similar = collect(SIMILAR, 16, 45)
    print("parecidas:", len(similar), flush=True)
    sentences = collect(SENTENCES, 12, 35)
    print("frases:", len(sentences), flush=True)

    feats = AudioFeatures(inference_framework="onnx")

    def make(words, copies, per_clip, at_word=True):
        parts = []
        for _ in range(copies):
            clips, ends = [], []
            for w in words:
                if at_word:
                    c, e = place(rng, w, sentences)
                else:
                    c = np.zeros(CLIP, np.float32)
                    w = np.tile(w, CLIP // len(w) + 2)
                    s = rng.integers(len(w) - CLIP)
                    c[:], e = w[s: s + CLIP], 0.0
                clips.append(room(rng, c, sentences))
                ends.append(e)
            parts.append(windows(feats.embed_clips(np.stack(clips), batch_size=64), ends if at_word else None, rng, per_clip))
        return np.concatenate(parts)

    pos = make(positive, 10, 3)
    neg = [make(similar, 6, 3), make(similar, 1, 3, at_word=False), make(sentences, 5, 6, at_word=False)]
    quiet = np.stack([(noise(rng, CLIP, []) * rng.uniform(0.0001, 0.3)).clip(-1, 1) * 32767 for _ in range(500)]).astype(np.int16)
    neg.append(windows(feats.embed_clips(quiet, batch_size=64), None, rng, 4))
    neg = np.concatenate(neg)
    print("ejemplos:", len(pos), "con el nombre,", len(neg), "sin él", flush=True)

    x = np.concatenate([pos, neg]).reshape(len(pos) + len(neg), -1)
    y = np.r_[np.ones(len(pos)), np.zeros(len(neg))]
    mean, std = x.mean(0), x.std(0) + 1e-3
    x = (x - mean) / std
    net = MLPClassifier((48, 24), alpha=0.02, batch_size=512, learning_rate_init=5e-4, max_iter=25, early_stopping=True,
                        n_iter_no_change=4, validation_fraction=0.08, random_state=3)
    net.fit(x, y)
    print(f"entrenado en {net.n_iter_} vueltas (validación {net.best_validation_score_:.4f})", flush=True)
    data = {"mean": mean, "std": std, "layers": len(net.coefs_)}
    for i, (w, b) in enumerate(zip(net.coefs_, net.intercepts_)):
        data[f"w{i}"], data[f"b{i}"] = w.astype(np.float32), b.astype(np.float32)
    np.savez_compressed(MODEL, **data)
    Detector()  # comprueba que se pueda cargar
    print(f"guardado: {MODEL.name} ({MODEL.stat().st_size // 1024} KB)", flush=True)


if __name__ == "__main__":
    main()
