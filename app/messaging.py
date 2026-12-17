"""Публикация событий в RabbitMQ (ЛР№4).

API Service — producer. После успешной операции (данные уже сохранены в БД)
сервисный слой вызывает `publisher.publish(event)`. Сообщение уходит в
topic-exchange `kinoteka.events` с routing key = тип события.

Решения:
* pika.BlockingConnection — эндпоинты FastAPI синхронные (выполняются в пуле потоков),
  поэтому достаточно синхронного клиента. Одно соединение на процесс, доступ под Lock.
* Publisher confirms (`confirm_delivery`) — брокер подтверждает, что принял сообщение.
* delivery_mode=2 — сообщение persistent (переживёт перезапуск брокера, если очередь durable).
* Недоступность брокера НЕ ломает HTTP-запрос: событие логируется как потерянное,
  а попытки переподключения на несколько секунд приостанавливаются, чтобы не тормозить API.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Protocol

import pika
from pika.exceptions import AMQPError

from shared.events import EXCHANGE, BaseEvent

log = logging.getLogger("kinoteka.events")


class EventPublisher(Protocol):
    def publish(self, event: BaseEvent) -> bool: ...


class RabbitPublisher:
    RETRY_PAUSE = 5.0  # сек: столько не пытаемся переподключаться после неудачи

    def __init__(self, url: str, exchange: str = EXCHANGE):
        self.url = url
        self.exchange = exchange
        self._lock = threading.Lock()
        self._connection: pika.BlockingConnection | None = None
        self._channel = None
        self._down_until = 0.0

    # --- соединение -----------------------------------------------------------
    def _params(self) -> pika.URLParameters:
        params = pika.URLParameters(self.url)
        params.socket_timeout = 2
        params.stack_timeout = 3
        params.blocked_connection_timeout = 5
        params.heartbeat = 30
        return params

    def _ensure_channel(self):
        if self._channel is not None and self._channel.is_open:
            return self._channel
        self._connection = pika.BlockingConnection(self._params())
        channel = self._connection.channel()
        channel.exchange_declare(exchange=self.exchange, exchange_type="topic", durable=True)
        channel.confirm_delivery()
        self._channel = channel
        log.info("Подключено к RabbitMQ, exchange=%s", self.exchange)
        return channel

    def _reset(self) -> None:
        try:
            if self._connection is not None and self._connection.is_open:
                self._connection.close()
        except Exception:  # соединение уже мёртвое — ничего страшного
            pass
        self._connection = self._channel = None

    # --- публикация -----------------------------------------------------------
    def publish(self, event: BaseEvent) -> bool:
        body = event.model_dump_json().encode("utf-8")
        props = pika.BasicProperties(
            content_type="application/json",
            delivery_mode=2,
            message_id=event.event_id,
            type=event.routing_key,
            timestamp=int(time.time()),
        )
        with self._lock:
            if time.monotonic() < self._down_until:
                log.warning("RabbitMQ недоступен, событие %s %s потеряно", event.routing_key, event.event_id)
                return False
            # Две попытки: первая может упасть на «протухшем» соединении (heartbeat), вторая — на новом
            for attempt in (1, 2):
                try:
                    channel = self._ensure_channel()
                    channel.basic_publish(exchange=self.exchange, routing_key=event.routing_key,
                                          body=body, properties=props)
                    log.info("--> RabbitMQ %s [%s] %d bytes", event.routing_key, event.event_id, len(body))
                    return True
                except (AMQPError, OSError) as exc:
                    self._reset()
                    log.warning("Публикация %s не удалась (попытка %d): %r", event.routing_key, attempt, exc)
            self._down_until = time.monotonic() + self.RETRY_PAUSE
            log.warning("Событие %s %s потеряно", event.routing_key, event.event_id)
            return False

    def close(self) -> None:
        with self._lock:
            self._reset()


class NullPublisher:
    """Ничего не отправляет (например, если RABBITMQ_URL пустой)."""

    def publish(self, event: BaseEvent) -> bool:
        log.info("(события отключены) %s", event.routing_key)
        return False
