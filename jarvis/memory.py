"""Memoria de Jarvis en un solo archivo SQLite.

- knowledge: fragmentos de conocimiento con su embedding (lo investigado, tus documentos, datos sobre ti).
- conversations / messages: historial de chats.
- actions: bitácora de cada herramienta usada y si tú la autorizaste.

La búsqueda semántica se hace en memoria con numpy (coseno). Es rápida hasta
cientos de miles de fragmentos; si un día se queda corta, se cambia a pgvector.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from .embeddings import embed

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS knowledge (
    id INTEGER PRIMARY KEY,
    content TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'nota',      -- nota | web | dato_usuario | documento
    created_at TEXT NOT NULL,
    embedding BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_knowledge_source ON knowledge(source);
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    conv_id TEXT NOT NULL,
    data TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conv_id, id);
CREATE TABLE IF NOT EXISTS actions (
    id INTEGER PRIMARY KEY,
    tool TEXT NOT NULL,
    args TEXT NOT NULL,
    risk TEXT NOT NULL,
    decision TEXT NOT NULL,                 -- auto | aprobada | rechazada
    result TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def chunk_text(text: str, size: int = 1200, overlap: int = 150) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    chunks: list[str] = []
    cur = ""
    for p in (p.strip() for p in text.split("\n")):
        if not p:
            continue
        while len(p) > size:
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(p[:size])
            p = p[size - overlap:]
        if cur and len(cur) + len(p) + 1 > size:
            chunks.append(cur)
            cur = cur[-overlap:] + "\n" + p
        else:
            cur = f"{cur}\n{p}" if cur else p
    if cur:
        chunks.append(cur)
    return chunks


class Store:
    def __init__(self, path: Path) -> None:
        self._lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self._ids: list[int] = []
        self._matrix: np.ndarray | None = None

    # ---------- conocimiento ----------
    def _load_matrix(self) -> None:
        rows = self.db.execute("SELECT id, embedding FROM knowledge ORDER BY id").fetchall()
        self._ids = [r["id"] for r in rows]
        self._matrix = (
            np.vstack([np.frombuffer(r["embedding"], dtype=np.float32) for r in rows]) if rows else None
        )

    async def add_knowledge(self, text: str, *, source: str = "", title: str = "", kind: str = "nota") -> int:
        chunks = chunk_text(text)
        if not chunks:
            return 0
        vecs = await embed(chunks, mode="document")
        with self._lock:
            self.db.executemany(
                "INSERT INTO knowledge(content, source, title, kind, created_at, embedding) VALUES (?,?,?,?,?,?)",
                [(c, source, title, kind, now(), v.tobytes()) for c, v in zip(chunks, vecs)],
            )
            self.db.commit()
            self._matrix = None
            self._ids = []
        return len(chunks)

    async def search(self, query: str, k: int = 5, kind: str | None = None, min_score: float = 0.0) -> list[dict]:
        qv = (await embed([query], mode="query"))[0]
        with self._lock:
            if self._matrix is None:
                self._load_matrix()
            if self._matrix is None:
                return []
            scores = self._matrix @ qv
            results: list[dict] = []
            for idx in np.argsort(-scores):
                score = float(scores[idx])
                if score < min_score:
                    break
                row = self.db.execute("SELECT * FROM knowledge WHERE id=?", (self._ids[idx],)).fetchone()
                if row is None or (kind and row["kind"] != kind):
                    continue
                results.append(
                    {
                        "id": row["id"],
                        "content": row["content"],
                        "source": row["source"],
                        "title": row["title"],
                        "kind": row["kind"],
                        "created_at": row["created_at"],
                        "score": round(score, 3),
                    }
                )
                if len(results) >= k:
                    break
        return results

    def get_source(self, source: str) -> dict | None:
        """Si ya guardamos esta fuente (p. ej. una URL), devuelve su contenido y fecha."""
        with self._lock:
            rows = self.db.execute(
                "SELECT content, title, created_at FROM knowledge WHERE source=? ORDER BY id", (source,)
            ).fetchall()
        if not rows:
            return None
        return {
            "title": rows[0]["title"],
            "created_at": rows[0]["created_at"],
            "content": "\n".join(r["content"] for r in rows),
        }

    def delete_kind(self, kind: str) -> None:
        with self._lock:
            self.db.execute("DELETE FROM knowledge WHERE kind=?", (kind,))
            self.db.commit()
            self._matrix = None
            self._ids = []

    def stats(self) -> dict:
        with self._lock:
            rows = self.db.execute("SELECT kind, COUNT(*) n FROM knowledge GROUP BY kind").fetchall()
        return {r["kind"]: r["n"] for r in rows}

    # ---------- conversaciones ----------
    def save_message(self, conv_id: str, message: dict) -> None:
        with self._lock:
            self.db.execute("INSERT OR IGNORE INTO conversations(id, created_at) VALUES (?,?)", (conv_id, now()))
            self.db.execute(
                "INSERT INTO messages(conv_id, data, created_at) VALUES (?,?,?)",
                (conv_id, json.dumps(message, ensure_ascii=False), now()),
            )
            self.db.commit()

    def used_tools(self, conv_id: str) -> set[str]:
        """Herramientas usadas en TODA la conversación, aunque el modelo ya no vea esos mensajes."""
        with self._lock:
            rows = self.db.execute(
                "SELECT data FROM messages WHERE conv_id=? AND data LIKE '%\"tool_calls\"%'", (conv_id,)
            ).fetchall()
        return {c["function"]["name"] for r in rows for c in json.loads(r["data"]).get("tool_calls") or []}

    def load_messages(self, conv_id: str, limit: int = 30, max_chars: int = 6000, tool_chars: int = 500) -> list[dict]:
        """Historial reciente, recortado para que el modelo no relea miles de tokens viejos en cada mensaje."""
        with self._lock:
            rows = self.db.execute(
                "SELECT data FROM messages WHERE conv_id=? ORDER BY id DESC LIMIT ?", (conv_id, limit)
            ).fetchall()
        msgs = [json.loads(r["data"]) for r in reversed(rows)]
        # Los resultados de herramientas ya cumplieron su función: se guardan cortos (Jarvis puede volver a consultarlos).
        for m in msgs:
            c = m.get("content") or ""
            if m.get("role") == "tool" and len(c) > tool_chars:
                m["content"] = c[:tool_chars] + " …(recortado)"
        # Tope total: se descartan los turnos más viejos.
        while msgs and sum(len(json.dumps(m, ensure_ascii=False)) for m in msgs) > max_chars:
            msgs.pop(0)
        # No empezar a la mitad de una cadena de herramientas: arrancar en un mensaje del usuario.
        while msgs and msgs[0].get("role") != "user":
            msgs.pop(0)
        return msgs

    # ---------- bitácora ----------
    def log_action(self, tool: str, args: dict, risk: str, decision: str, result: str) -> None:
        with self._lock:
            self.db.execute(
                "INSERT INTO actions(tool, args, risk, decision, result, created_at) VALUES (?,?,?,?,?,?)",
                (tool, json.dumps(args, ensure_ascii=False), risk, decision, result[:2000], now()),
            )
            self.db.commit()
