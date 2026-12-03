"""Cerebro híbrido: OpenAI u Ollama con la misma interfaz, y respaldo automático."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from openai import AsyncOpenAI

from .config import settings

log = logging.getLogger("jarvis.llm")

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


def clean_text(text: str | None) -> str:
    """Quita los bloques de 'pensamiento' que algunos modelos locales devuelven."""
    return _THINK.sub("", text or "").strip()


@dataclass
class Backend:
    name: str
    client: AsyncOpenAI
    model: str


class LLM:
    def __init__(self) -> None:
        self.backends: dict[str, Backend] = {
            "ollama": Backend(
                "ollama",
                AsyncOpenAI(base_url=f"{settings.ollama_url}/v1", api_key="ollama", timeout=300),
                settings.ollama_model,
            )
        }
        if settings.openai_api_key:
            self.backends["openai"] = Backend(
                "openai", AsyncOpenAI(api_key=settings.openai_api_key, timeout=120), settings.openai_model
            )

    def order(self) -> list[Backend]:
        primary = settings.provider if settings.provider in self.backends else "ollama"
        rest = [b for n, b in self.backends.items() if n != primary]
        return [self.backends[primary], *rest]

    def describe(self) -> list[dict]:
        return [{"provider": b.name, "model": b.model} for b in self.order()]

    async def chat(self, messages: list[dict], tools: list[dict] | None = None):
        """Devuelve (mensaje, nombre_del_proveedor). Prueba el principal y luego el respaldo."""
        last_error: Exception | None = None
        for backend in self.order():
            try:
                kwargs = {"model": backend.model, "messages": messages}
                if tools:
                    kwargs["tools"] = tools
                resp = await backend.client.chat.completions.create(**kwargs)
                return resp.choices[0].message, backend.name
            except Exception as e:  # noqa: BLE001 - cualquier fallo → probar el respaldo
                log.warning("Fallo con %s (%s): %s", backend.name, backend.model, e)
                last_error = e
        raise RuntimeError(f"Ningún modelo respondió. Último error: {last_error}")

    async def chat_stream(self, messages: list[dict], tools: list[dict] | None, on_text):
        """Como chat(), pero va entregando el texto mientras se genera (on_text(trozo)).
        Devuelve (mensaje, proveedor) con .content y .tool_calls ya completos."""
        import uuid
        from types import SimpleNamespace as NS

        last_error: Exception | None = None
        for backend in self.order():
            started = False
            try:
                kwargs = {"model": backend.model, "messages": messages, "stream": True}
                if tools:
                    kwargs["tools"] = tools
                stream = await backend.client.chat.completions.create(**kwargs)
                content: list[str] = []
                calls: dict[int, dict] = {}
                async for chunk in stream:
                    if not chunk.choices:
                        continue
                    delta = chunk.choices[0].delta
                    if delta.content:
                        started = True
                        content.append(delta.content)
                        await on_text(delta.content)
                    for tc in delta.tool_calls or []:
                        started = True
                        slot = calls.setdefault(tc.index if tc.index is not None else len(calls),
                                                {"id": None, "name": "", "args": ""})
                        if tc.id:
                            slot["id"] = tc.id
                        if tc.function and tc.function.name:
                            slot["name"] += tc.function.name
                        if tc.function and tc.function.arguments:
                            slot["args"] += tc.function.arguments
                tool_calls = [
                    NS(id=c["id"] or f"call_{uuid.uuid4().hex[:12]}",
                       function=NS(name=c["name"], arguments=c["args"] or "{}"))
                    for _, c in sorted(calls.items())
                ]
                return NS(content="".join(content), tool_calls=tool_calls or None), backend.name
            except Exception as e:  # noqa: BLE001
                if started:  # ya se mostró/dijo algo: no mezclar con otro modelo
                    raise
                log.warning("Fallo con %s (%s): %s", backend.name, backend.model, e)
                last_error = e
        raise RuntimeError(f"Ningún modelo respondió. Último error: {last_error}")
