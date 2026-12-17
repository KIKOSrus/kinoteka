
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from notifier.auth import AuthError, identity_from_token
from notifier.config import QUEUE_NAME, RABBITMQ_URL
from notifier.consumer import EventConsumer
from notifier.manager import ConnectionManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
log = logging.getLogger("notifier")

AUTH_FAILED = 4401  # свой код закрытия (диапазон 4000–4999 — для приложений)

manager = ConnectionManager()
consumer = EventConsumer(RABBITMQ_URL, QUEUE_NAME, manager)


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(consumer.run())
    log.info("Notification Service запущен")
    yield
    task.cancel()
    await consumer.close()


app = FastAPI(title="Кинотека — Notification Service", version="4.0.0", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok", "rabbitmq": consumer.status}


@app.get("/stats")
def stats():
    return {**manager.stats(), "rabbitmq": consumer.status,
            "events_processed": consumer.processed, "events_rejected": consumer.rejected}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, token: str | None = None):
    await websocket.accept()
    try:
        identity = identity_from_token(token)
    except AuthError as exc:
        # Сначала объясняем причину сообщением, потом закрываем — так её увидит любой клиент
        await websocket.send_json({"type": "error", "code": AUTH_FAILED, "detail": str(exc)})
        await websocket.close(code=AUTH_FAILED)
        return

    client = await manager.connect(websocket, identity)
    try:
        while True:  # держим соединение; от клиента ждём только "ping"
            if (await websocket.receive_text()).strip().lower() == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(client)
