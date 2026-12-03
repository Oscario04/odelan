"""Configuración leída del archivo .env."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _get(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


AVATARS = ("pixel", "mayordomo3d", "mayordomo3d-color", "mayordomo", "robot", "particulas", "esfera")


def _avatar() -> str:
    """Personaje que se muestra en el panel y en la ventana flotante."""
    value = _get("JARVIS_AVATAR", "mayordomo").lower().replace("í", "i")
    return value if value in AVATARS else "mayordomo"


@dataclass(frozen=True)
class Settings:
    user_name: str = _get("JARVIS_USER_NAME", "")
    provider: str = _get("LLM_PROVIDER", "openai").lower()
    openai_api_key: str = _get("OPENAI_API_KEY")
    openai_model: str = _get("OPENAI_MODEL", "gpt-5-mini")
    ollama_url: str = _get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
    ollama_model: str = _get("OLLAMA_MODEL", "qwen3:4b")
    embed_model: str = _get("EMBED_MODEL", "nomic-embed-text")
    data_dir: Path = Path(_get("JARVIS_DATA_DIR", str(ROOT / "data")))
    workspace: Path = Path(_get("JARVIS_WORKSPACE", str(ROOT / "workspace")))
    host: str = _get("JARVIS_HOST", "127.0.0.1")
    port: int = int(_get("JARVIS_PORT", "8765"))
    avatar: str = _avatar()


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
settings.workspace.mkdir(parents=True, exist_ok=True)
