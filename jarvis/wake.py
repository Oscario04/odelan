"""Palabra de activación: "Odelan" (sola, o con "hey" u "oye" antes). Todo se procesa en la Mac.

1. Un detector muy pequeño escucha siempre. Usa la base de openWakeWord y una red propia, entrenada con voces
   sintéticas (wake_train.py → wake_odelan.npz). Solo decide si VALE LA PENA revisar lo que se oyó.
2. Whisper confirma que de verdad se dijo el nombre. El detector solo nunca activa a Odelan.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

MODEL = Path(__file__).with_name("wake_odelan.npz")
WINDOW = 16  # 16 pasos de 80 ms = 1.28 s

# Pista para Whisper: sin ella escribe el nombre como "o de lan", "Odilan"…
PROMPT = "Hey Odelan. Oye Odelan."
# Cómo puede escribirlo Whisper. Tiene que ser la palabra completa: "modelan", "adelante" y "o de la" no cuentan.
NAME = r"(?:h?[oó][dz][eé]l[aá][nm]|[oó]de\s+l[aá]n)"
HEARD_RE = re.compile(rf"\b{NAME}\b", re.IGNORECASE)
# Al inicio de lo que dijiste, una o varias veces: "Hey Odelan. Odelan, para."
LEADING_RE = re.compile(rf"^(?:\W*(?:(?:hey|hei|ey|oye|okey|ok|hola)\W+)?{NAME}\b\W*)+", re.IGNORECASE)


# Formas más raras ("Ayodelan", "Oselan", "yo de Lanz"): solo cuentan si el detector está casi seguro.
LOOSE_RE = re.compile(r"\b(?:ay[ou]del[aá]n|[oó]sel[aá]n|[oó]del[aá]{2}n|[oy]o\s+de\s+l[ae]n[dzs]?|o\s+de\s+elan|oyelan|"
                      r"h?o\s?de\s?l[aá]n[dz])\b", re.IGNORECASE)
SURE = 0.98


def find(text: str, score: float = 0.0) -> re.Match | None:
    """Dónde está el nombre en lo que entendió Whisper. score: qué tan seguro estaba el detector."""
    return HEARD_RE.search(text) or (LOOSE_RE.search(text) if score >= SURE else None)


def heard(text: str, score: float = 0.0) -> bool:
    return find(text, score) is not None


class Detector:
    """Recibe audio de 80 ms (1280 muestras int16 a 16 kHz) y devuelve de 0 a 1 qué tanto suena a "Odelan"."""

    def __init__(self, path: Path = MODEL) -> None:
        from openwakeword.utils import AudioFeatures, download_models

        download_models(model_names=["hey_jarvis"])  # solo si faltan; trae también la base que se usa aquí
        with np.load(path) as m:
            self.mean, self.std = m["mean"].astype(np.float32), m["std"].astype(np.float32)
            self.layers = [(m[f"w{i}"].astype(np.float32), m[f"b{i}"].astype(np.float32)) for i in range(int(m["layers"]))]
        self.features = AudioFeatures(inference_framework="onnx")
        self.reset()

    def reset(self) -> None:
        self.features.reset()
        self._seen = 0

    def score(self, x: np.ndarray) -> np.ndarray:
        x = (x.reshape(len(x), -1) - self.mean) / self.std
        for i, (w, b) in enumerate(self.layers):
            x = x @ w + b
            if i < len(self.layers) - 1:
                x = np.maximum(x, 0)
        return 1 / (1 + np.exp(-np.clip(x[:, 0], -30, 30)))

    def predict(self, frame: np.ndarray) -> float:
        self.features(frame)
        self._seen += 1
        if self._seen < WINDOW:  # tras reiniciar, la memoria trae relleno: sus resultados no valen
            return 0.0
        return float(self.score(self.features.get_features(WINDOW))[0])
