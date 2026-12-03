"""Puerta de autorización: toda acción con efectos espera tu "Sí" antes de ejecutarse.

Las solicitudes se envían a todos los canales conectados (panel web, y más
adelante Telegram y voz). La primera respuesta que llegue decide. Si nadie
responde en el tiempo límite, la acción se rechaza.
"""
from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable

Listener = Callable[[dict], Awaitable[None]]


class ApprovalBroker:
    def __init__(self, timeout_s: int = 600) -> None:
        self.timeout_s = timeout_s
        self.pending: dict[str, tuple[asyncio.Future, dict]] = {}
        self.listeners: list[Listener] = []

    def add_listener(self, fn: Listener) -> None:
        self.listeners.append(fn)

    async def _notify(self, event: dict) -> None:
        for fn in list(self.listeners):
            try:
                await fn(event)
            except Exception:  # noqa: BLE001 - un canal caído no debe tumbar a los demás
                pass

    def pending_requests(self) -> list[dict]:
        return [info for _, info in self.pending.values()]

    async def request(self, tool: str, args: dict, summary: str, conv_id: str, review: bool = False) -> bool:
        """review: hay que leer el texto completo, así que no se puede aprobar por voz."""
        req_id = uuid.uuid4().hex[:12]
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        info = {
            "type": "approval_request",
            "id": req_id,
            "tool": tool,
            "summary": summary,
            "args": args,
            "conv_id": conv_id,
            "review": review,
        }
        self.pending[req_id] = (fut, info)
        await self._notify(info)
        try:
            return await asyncio.wait_for(fut, timeout=self.timeout_s)
        except asyncio.TimeoutError:
            return False
        finally:
            self.pending.pop(req_id, None)
            approved = fut.done() and not fut.cancelled() and fut.result()
            await self._notify(
                {"type": "approval_resolved", "id": req_id, "approved": bool(approved), "conv_id": conv_id}
            )

    def resolve(self, req_id: str, approved: bool) -> bool:
        entry = self.pending.get(req_id)
        if not entry or entry[0].done():
            return False
        entry[0].set_result(bool(approved))
        return True
