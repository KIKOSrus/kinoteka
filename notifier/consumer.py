
from __future__ import annotations

import asyncio
import logging

import aio_pika
from aio_pika.abc import AbstractIncomingMessage

from notifier.manager import ConnectionManager
from notifier.notifications import build_notifications
from shared.events import EXCHANGE, parse_event

log = logging.getLogger("notifier.rabbit")


class EventConsumer:
    RECONNECT_DELAY = 3  # сек между попытками первого подключения

    def __init__(self, url: str, queue_name: str, manager: ConnectionManager):
        self.url = url
        self.queue_name = queue_name
        self.manager = manager
        self.connection: aio_pika.abc.AbstractRobustConnection | None = None
        self.status = "connecting"
        self.processed = 0
        self.rejected = 0

    async def run(self) -> None:
        # Первое подключение — с повторами: брокер мог ещё не подняться.
        # Дальше connect_robust сам переподключается и восстанавливает очередь и подписку.
        while self.connection is None:
            try:
                self.connection = await aio_pika.connect_robust(self.url)
            except Exception as exc:
                log.warning("RabbitMQ недоступен (%r), повтор через %d с", exc, self.RECONNECT_DELAY)
                await asyncio.sleep(self.RECONNECT_DELAY)

        try:
            channel = await self.connection.channel()
            await channel.set_qos(prefetch_count=20)
            exchange = await channel.declare_exchange(EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True)
            queue = await channel.declare_queue(self.queue_name, durable=True)
            await queue.bind(exchange, routing_key="#")
            await queue.consume(self.on_message)
        except Exception:
            self.status = "failed"
            log.exception("Не удалось настроить очередь")
            raise
        self.status = "consuming"
        log.info("Подписка оформлена: exchange=%s -> queue=%s (routing key '#')", EXCHANGE, self.queue_name)

    async def on_message(self, message: AbstractIncomingMessage) -> None:
        try:
            event = parse_event(message.body)
        except ValueError as exc:
            self.rejected += 1
            log.error("<-- битое сообщение (routing_key=%s) отклонено: %s", message.routing_key, exc)
            await message.reject(requeue=False)
            return

        log.info("<-- RabbitMQ %s [%s]", event.type, event.event_id)
        planned = build_notifications(event)
        if not planned:
            log.info("  уведомлений для этого события нет")
        for notification, audience in planned:
            sent = await self.manager.deliver(notification, audience)
            log.info("  «%s» -> %s: доставлено %d клиент(ам)", notification.title, audience.describe(), sent)
        self.processed += 1
        await message.ack()

    async def close(self) -> None:
        if self.connection is not None:
            await self.connection.close()
        self.status = "stopped"
