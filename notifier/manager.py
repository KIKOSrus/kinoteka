
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from notifier.auth import Identity
from notifier.notifications import Audience, Notification

log = logging.getLogger("notifier.ws")


@dataclass(eq=False)  # сравнение по identity: два подключения одного юзера — разные клиенты
class Client:
    websocket: object  # fastapi.WebSocket (нужен только метод send_json)
    identity: Identity

    @property
    def label(self) -> str:
        i = self.identity
        return f"{i.username or 'user'}#{i.user_id}({i.role})"


class ConnectionManager:
    def __init__(self) -> None:
        self._clients: set[Client] = set()
        self.delivered = 0

    async def connect(self, websocket, identity: Identity) -> Client:
        client = Client(websocket, identity)
        self._clients.add(client)
        await websocket.send_json({
            "type": "welcome",
            "user_id": identity.user_id,
            "username": identity.username,
            "role": identity.role,
            "text": "Подключено к сервису уведомлений",
        })
        log.info("+ %s подключился (всего клиентов: %d)", client.label, len(self._clients))
        return client

    def disconnect(self, client: Client) -> None:
        if client in self._clients:
            self._clients.discard(client)
            log.info("- %s отключился (всего клиентов: %d)", client.label, len(self._clients))

    def recipients(self, audience: Audience) -> list[Client]:
        return [c for c in self._clients if audience.matches(c.identity.user_id, c.identity.role)]

    async def deliver(self, notification: Notification, audience: Audience) -> int:
        targets = self.recipients(audience)
        message = notification.to_message()
        results = await asyncio.gather(*(c.websocket.send_json(message) for c in targets),
                                       return_exceptions=True)
        sent = 0
        for client, result in zip(targets, results):
            if isinstance(result, Exception):
                log.warning("  не удалось отправить %s: %r", client.label, result)
                self.disconnect(client)
            else:
                sent += 1
                log.info("  => %s: %s — %s", client.label, notification.title, notification.text)
        self.delivered += sent
        return sent

    def stats(self) -> dict:
        return {
            "connected": len(self._clients),
            "clients": sorted(c.label for c in self._clients),
            "delivered_total": self.delivered,
        }
