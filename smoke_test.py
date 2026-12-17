import argparse
import json
import sys
import time
import uuid

import httpx
from websockets.sync.client import connect

sys.stdout.reconfigure(errors="replace")

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, ok, detail))
    print(f"  [{'OK' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""), flush=True)
    return ok


def wait_ready(http: httpx.Client, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if http.get("/health").status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(2)
    return False


def login(http: httpx.Client, username: str, password: str) -> str:
    r = http.post("/api/auth/login", json={"username": username, "password": password})
    r.raise_for_status()
    return r.json()["access_token"]


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://localhost", help="адрес nginx или API")
    p.add_argument("--ws", default=None, help="адрес WebSocket (по умолчанию <base>/ws)")
    p.add_argument("--wait", type=float, default=60, help="сколько секунд ждать готовности системы")
    args = p.parse_args()
    ws_url = args.ws or args.base.replace("http", "ws", 1).rstrip("/") + "/ws"

    print(f"Проверка системы: {args.base}  (WebSocket: {ws_url})")
    http = httpx.Client(base_url=args.base, timeout=10)

    print("\n1. API и база данных")
    if not check("API отвечает, БД доступна (/health)", wait_ready(http, args.wait)):
        return finish()
    try:
        admin = login(http, "admin", "admin12345")
        alice = login(http, "alice", "alicepass")
        check("вход admin и alice (JWT)", True)
    except httpx.HTTPError as exc:
        check("вход admin и alice (JWT)", False, f"{exc!r} — есть ли тестовые данные? (SEED_DEMO_DATA)")
        return finish()
    movies = http.get("/api/movies", headers={"Authorization": f"Bearer {alice}"}).json()
    check("каталог из PostgreSQL", len(movies) > 0, f"{len(movies)} фильмов")

    print("\n2. gRPC Recommender")
    r = http.get("/api/recommendations?limit=3", headers={"Authorization": f"Bearer {alice}"})
    ok = r.status_code == 200
    check("GET /api/recommendations -> gRPC Recommend", ok,
          f"strategy={r.json()['strategy']}, {len(r.json()['items'])} шт." if ok else f"HTTP {r.status_code} {r.text}")
    r = http.get(f"/api/movies/{movies[0]['id']}/similar?limit=3", headers={"Authorization": f"Bearer {alice}"})
    check("GET /api/movies/{id}/similar -> gRPC FindSimilar", r.status_code == 200, f"HTTP {r.status_code}")

    print("\n3. RabbitMQ -> Notification Service -> WebSocket")
    title = f"Smoke-test {uuid.uuid4().hex[:6]}"
    movie_id = None
    try:
        with connect(f"{ws_url}?token={alice}", open_timeout=5) as ws:
            hello = json.loads(ws.recv(timeout=5))
            check("WebSocket: подключение с JWT", hello.get("type") == "welcome", f"как {hello.get('username')}")

            r = http.post("/api/movies", headers={"Authorization": f"Bearer {admin}"},
                          json={"title": title, "release_year": 2024, "genres": ["Фантастика"]})
            movie_id = r.json().get("id") if r.status_code == 201 else None
            check("admin создаёт фильм -> событие movie.created", movie_id is not None, f"HTTP {r.status_code}")

            got = None
            deadline = time.monotonic() + 10
            while got is None and time.monotonic() < deadline:
                msg = json.loads(ws.recv(timeout=max(0.1, deadline - time.monotonic())))
                if msg.get("type") == "notification" and title in msg.get("text", ""):
                    got = msg
            check("alice получила уведомление по WebSocket", got is not None,
                  f"«{got['title']}: {got['text']}»" if got else "не пришло за 10 с")
    except TimeoutError:
        check("alice получила уведомление по WebSocket", False, "не пришло за 10 с")
    except Exception as exc:  # нет соединения, ошибка рукопожатия и т.п.
        check("WebSocket: подключение с JWT", False, repr(exc))
    finally:
        if movie_id:
            http.delete(f"/api/movies/{movie_id}", headers={"Authorization": f"Bearer {admin}"})

    return finish()


def finish() -> int:
    failed = [name for name, ok, _ in results if not ok]
    print("\n" + ("ВСЕ КОМПОНЕНТЫ РАБОТАЮТ" if not failed else f"ОШИБКИ: {len(failed)} из {len(results)}"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
