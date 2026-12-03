"""Buzones de Gmail (API oficial). La conexión y los permisos están en google.py."""
from __future__ import annotations

import asyncio
import base64
from email.utils import parsedate_to_datetime  # noqa: F401 - útil al depurar fechas
from html import unescape
from urllib.parse import quote

from . import google
from .mailbox import Box, BoxDown, Draft, Mail, MailNotFound, build_message

BULK = {"CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_FORUMS"}
SKIP = {"DRAFT", "SPAM", "TRASH"}


def gmail_boxes() -> list[Box]:
    return [GmailBox(a) for a in google.accounts()]


class GmailBox(Box):
    kind = "Gmail"
    renew = "uv run jarvis-google"

    async def _api(self, method: str, path: str, **kw) -> dict:
        try:
            return await google._api(method, f"{google.GMAIL}/{path}", self.account, **kw)
        except google.NotConnected as e:
            raise BoxDown(str(e)) from e

    def _mail(self, m: dict) -> Mail:
        h, labels = google._headers(m), set(m.get("labelIds", []))
        return Mail(
            account=self.account, rid=m["id"], sender=h.get("from", ""), subject=h.get("subject", ""),
            date=h.get("date", ""), snippet=unescape(m.get("snippet", "")), ts=int(m.get("internalDate", 0)) / 1000,
            unread="UNREAD" in labels, bulk=bool(labels & BULK), to=h.get("to", ""), cc=h.get("cc", ""),
            message_id=h.get("message-id", ""), references=h.get("references", ""), thread=m.get("threadId", ""),
            link=f"https://mail.google.com/mail/?authuser={quote(self.account)}#all/{m['id']}",
        )

    async def _metadata(self, rid: str) -> dict:
        return await self._api("GET", f"messages/{rid}", params={
            "format": "metadata", "metadataHeaders": ["From", "To", "Cc", "Subject", "Date"]})

    async def search(self, query: str, limit: int) -> tuple[list[Mail], list[str]]:
        data = await self._api("GET", "messages", params={"q": query or "in:inbox", "maxResults": limit})
        found = await asyncio.gather(*(self._metadata(m["id"]) for m in data.get("messages", [])))
        return [self._mail(m) for m in found], []

    async def get(self, rid: str) -> Mail:
        try:
            raw = await self._api("GET", f"messages/{rid}", params={"format": "full"})
        except google.GoogleError as e:
            if e.status == 404:
                raise MailNotFound(rid) from e
            raise
        mail = self._mail(raw)
        mail.body = google._body(raw.get("payload", {}))

        def walk(part: dict) -> None:
            if part.get("filename"):
                mail.attachments.append(part["filename"])
            for sub in part.get("parts", []) or []:
                walk(sub)

        walk(raw.get("payload", {}))
        return mail

    async def changes(self, cursor, since, known):
        if not cursor:
            return [], str((await self._api("GET", "profile"))["historyId"])
        try:
            rids, latest = await self._history(cursor)
        except google.GoogleError as e:
            if e.status != 404:
                raise
            rids, latest = await self._recover(since)  # el historial ya venció (muchos días apagada)
        out = []
        for rid in rids:
            if known(rid):
                continue
            try:
                raw = await self._metadata(rid)
            except google.GoogleError as e:
                if e.status == 404:  # lo borraron antes de avisar
                    continue
                raise
            labels = set(raw.get("labelIds", []))
            if "INBOX" in labels and not labels & SKIP:
                out.append(self._mail(raw))
        return out, latest

    async def _history(self, start: str) -> tuple[list[str], str]:
        rids: dict[str, None] = {}
        latest, page = start, ""
        while True:
            params = {"startHistoryId": start, "historyTypes": "messageAdded", "labelId": "INBOX", "maxResults": 500}
            if page:
                params["pageToken"] = page
            data = await self._api("GET", "history", params=params)
            for h in data.get("history", []):
                for added in h.get("messagesAdded", []):
                    rids[added["message"]["id"]] = None
            latest, page = str(data.get("historyId", latest)), data.get("nextPageToken", "")
            if not page:
                return list(rids), latest

    async def _recover(self, since: int) -> tuple[list[str], str]:
        latest = str((await self._api("GET", "profile"))["historyId"])  # antes de listar: no se pierde nada
        rids: list[str] = []
        page = ""
        while len(rids) < 500:
            params = {"q": f"in:inbox after:{since}", "maxResults": 100}
            if page:
                params["pageToken"] = page
            data = await self._api("GET", "messages", params=params)
            rids += [m["id"] for m in data.get("messages", [])]
            page = data.get("nextPageToken", "")
            if not page:
                break
        return list(reversed(rids)), latest

    async def compose(self, draft: Draft, send: bool) -> str:
        msg = build_message(self.account, draft)
        body = {"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}
        if draft.reply_to and draft.reply_to.thread:
            body["threadId"] = draft.reply_to.thread
        if send:
            await self._api("POST", "messages/send", json=body)
        else:
            await self._api("POST", "drafts", json={"message": body})
        return ""
