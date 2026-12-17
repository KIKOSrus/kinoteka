import argparse
import json
import sys
import time
from datetime import datetime

import httpx
from websockets.exceptions import ConnectionClosed, InvalidHandshake
from websockets.sync.client import connect

sys.stdout.reconfigure(errors="replace")  # на случай консоли без UTF-8


def ts() -> str:
    return datetime.now().strftime("%H:%M:%S")


def login(api: str, username: str, password: str) -> str:
    r = httpx.post(f"{api}/api/auth/login", json={"username": username, "password": password}, timeout=5)
    if r.status_code != 200:
        sys.exit(f"Вход не удался ({r.status_code}): {r.text}")
    print(f"[{ts()}] Вход выполнен как {username}, JWT получен")
    return r.json()["access_token"]


def show(msg: dict) -> bool:
    """Печатает сообщение. Возвращает True, если нужно заново получить токен."""
    kind = msg.get("type")
    if kind == "welcome":
        print(f"[{ts()}] Подключено к уведомлениям: {msg.get('username')} "
              f"(id={msg.get('user_id')}, роль {msg.get('role')}). Жду события... (Ctrl+C — выход)")
    elif kind == "notification":
        print(f"\n[{ts()}] *** {msg['title']} ***")
        print(f"           {msg['text']}")
        print(f"           ({msg['kind']}, {json.dumps(msg.get('data', {}), ensure_ascii=False)})")
    elif kind == "error":
        print(f"[{ts()}] Ошибка сервера: {msg.get('detail')}")
        return msg.get("code") == 4401
    elif kind != "pong":
        print(f"[{ts()}] {msg}")
    return False


def main() -> None:
    p = argparse.ArgumentParser(description="Клиент уведомлений Кинотеки")
    p.add_argument("username")
    p.add_argument("password")
    p.add_argument("--api", default="http://localhost", help="адрес REST API (по умолчанию nginx)")
    p.add_argument("--ws", default="ws://localhost/ws", help="адрес WebSocket (по умолчанию через nginx)")
    args = p.parse_args()

    token = login(args.api, args.username, args.password)
    delay = 1
    while True:
        need_login = False
        try:
            with connect(f"{args.ws}?token={token}", open_timeout=5) as ws:
                delay = 1
                for raw in ws:
                    if show(json.loads(raw)):
                        need_login = True
            print(f"[{ts()}] Сервер закрыл соединение")
        except (ConnectionClosed, InvalidHandshake, OSError, TimeoutError) as exc:
            print(f"[{ts()}] Нет соединения с сервисом уведомлений: {exc!r}")
        except KeyboardInterrupt:
            print("\nВыход")
            return

        try:
            if need_login:
                token = login(args.api, args.username, args.password)
            print(f"[{ts()}] Переподключение через {delay} с...")
            time.sleep(delay)
            delay = min(delay * 2, 30)
        except KeyboardInterrupt:
            print("\nВыход")
            return


if __name__ == "__main__":
    main()
