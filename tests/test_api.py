import uuid

import pytest
from fastapi.testclient import TestClient

from app.deps import get_event_publisher
from app.main import app

client = TestClient(app)


class RecordingPublisher:
    """Вместо RabbitMQ: запоминает опубликованные события (ЛР№4)."""
    def __init__(self):
        self.events = []

    def publish(self, event):
        self.events.append(event)
        return True

    def of_type(self, type_):
        return [e for e in self.events if e.type == type_]


EVENTS = RecordingPublisher()
app.dependency_overrides[get_event_publisher] = lambda: EVENTS


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def login(username, password):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="module")
def admin():
    return login("admin", "admin12345")


@pytest.fixture(scope="module")
def user():
    name = "u" + uuid.uuid4().hex[:8]
    r = client.post("/api/auth/register", json={"username": name, "email": f"{name}@ex.com", "password": "secret1"})
    assert r.status_code == 201
    assert r.json()["role"] == "user" and "password" not in r.json()
    return {"name": name, "token": login(name, "secret1"), "id": r.json()["id"]}


def test_register_duplicate_and_validation(user):
    r = client.post("/api/auth/register", json={"username": user["name"], "email": "x@ex.com", "password": "secret1"})
    assert r.status_code == 409
    assert client.post("/api/auth/register", json={"username": "ab", "email": "bad", "password": "1"}).status_code == 422


def test_login_wrong_password(user):
    assert client.post("/api/auth/login", json={"username": user["name"], "password": "nope"}).status_code == 401


def test_protected_requires_token():
    assert client.get("/api/movies").status_code == 401
    assert client.get("/api/movies", headers=auth("garbage")).status_code == 401
    assert client.get("/health").status_code == 200


def test_me(user):
    r = client.get("/api/auth/me", headers=auth(user["token"]))
    assert r.status_code == 200 and r.json()["username"] == user["name"]


def test_movies_crud_admin_only(admin, user):
    body = {"title": "Тест-фильм", "release_year": 2020, "genres": ["Тест"]}
    assert client.post("/api/movies", json=body, headers=auth(user["token"])).status_code == 403
    r = client.post("/api/movies", json=body, headers=auth(admin))
    assert r.status_code == 201
    mid = r.json()["id"]
    assert r.json()["genres"][0]["name"] == "Тест"

    assert client.get(f"/api/movies/{mid}", headers=auth(user["token"])).status_code == 200
    assert client.get("/api/movies?genre=Тест", headers=auth(user["token"])).json()[0]["id"] == mid
    assert client.get("/api/movies?search=тест-фи", headers=auth(user["token"])).status_code == 200

    r = client.patch(f"/api/movies/{mid}", json={"director": "Я", "genres": []}, headers=auth(admin))
    assert r.status_code == 200 and r.json()["director"] == "Я" and r.json()["genres"] == []
    assert client.patch(f"/api/movies/{mid}", json={"release_year": 1}, headers=auth(admin)).status_code == 422

    assert client.delete(f"/api/movies/{mid}", headers=auth(user["token"])).status_code == 403
    assert client.delete(f"/api/movies/{mid}", headers=auth(admin)).status_code == 204
    assert client.get(f"/api/movies/{mid}", headers=auth(admin)).status_code == 404


def test_library(user):
    h = auth(user["token"])
    movies = client.get("/api/movies", headers=h).json()
    mid = movies[0]["id"]
    assert client.post("/api/library", json={"movie_id": mid}, headers=h).status_code == 204
    assert client.post("/api/library", json={"movie_id": mid}, headers=h).status_code == 204  # идемпотентно
    assert [m["id"] for m in client.get("/api/library", headers=h).json()] == [mid]
    assert client.post("/api/library", json={"movie_id": 999999}, headers=h).status_code == 404
    assert client.delete(f"/api/library/{mid}", headers=h).status_code == 204
    assert client.delete(f"/api/library/{mid}", headers=h).status_code == 404


def test_playlists_flow_and_permissions(user, admin):
    h = auth(user["token"])
    movies = client.get("/api/movies", headers=h).json()
    m1, m2 = movies[0]["id"], movies[1]["id"]

    r = client.post("/api/playlists", json={"name": "Мой", "movie_ids": [m1]}, headers=h)
    assert r.status_code == 201
    pid = r.json()["id"]
    assert r.json()["owner_id"] == user["id"]

    r = client.put(f"/api/playlists/{pid}/movies/{m2}", headers=h)
    assert r.status_code == 200 and len(r.json()["movies"]) == 2
    r = client.delete(f"/api/playlists/{pid}/movies/{m1}", headers=h)
    assert [m["id"] for m in r.json()["movies"]] == [m2]
    assert client.patch(f"/api/playlists/{pid}", json={"name": "Новое"}, headers=h).json()["name"] == "Новое"

    # чужой пользователь не может менять, но может сохранить
    other = "o" + uuid.uuid4().hex[:8]
    client.post("/api/auth/register", json={"username": other, "email": f"{other}@ex.com", "password": "secret1"})
    ho = auth(login(other, "secret1"))
    assert client.delete(f"/api/playlists/{pid}", headers=ho).status_code == 403
    assert client.put(f"/api/playlists/{pid}/save", headers=ho).status_code == 204
    assert [p["id"] for p in client.get("/api/playlists/saved", headers=ho).json()] == [pid]
    assert client.delete(f"/api/playlists/{pid}/save", headers=ho).status_code == 204
    assert client.delete(f"/api/playlists/{pid}/save", headers=ho).status_code == 404
    assert client.put("/api/playlists/999999/save", headers=ho).status_code == 404

    assert client.delete(f"/api/playlists/{pid}", headers=h).status_code == 204
    assert client.get(f"/api/playlists/{pid}", headers=h).status_code == 404


def test_admin_users(admin, user):
    assert client.get("/api/users", headers=auth(user["token"])).status_code == 403
    assert client.get("/api/users", headers=auth(admin)).status_code == 200
    r = client.patch(f"/api/users/{user['id']}/role", json={"role": "admin"}, headers=auth(admin))
    assert r.json()["role"] == "admin"
    client.patch(f"/api/users/{user['id']}/role", json={"role": "user"}, headers=auth(admin))


def test_swagger_form_token(user):
    r = client.post("/api/auth/token", data={"username": user["name"], "password": "secret1"})
    assert r.status_code == 200 and r.json()["token_type"] == "bearer"


def test_expired_token():
    import jwt, datetime
    from app.config import SECRET_KEY, JWT_ALGORITHM
    t = jwt.encode({"sub": "1", "exp": datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=5)},
                   SECRET_KEY, algorithm=JWT_ALGORITHM)
    assert client.get("/api/auth/me", headers=auth(t)).status_code == 401


# ---------------------------------------------------------------------------
# ЛР№3: рекомендации через gRPC (сервер поднимается фикстурой grpc_addr)
# ---------------------------------------------------------------------------
@pytest.fixture
def recommender(grpc_addr):
    from app.deps import get_recommender_client
    from app.grpc_client import RecommenderClient

    rc = RecommenderClient(grpc_addr, timeout=3)
    app.dependency_overrides[get_recommender_client] = lambda: rc
    yield rc
    app.dependency_overrides.pop(get_recommender_client, None)
    rc.close()


def test_recommendations_cold_start(user, recommender):
    r = client.get("/api/recommendations?limit=3", headers=auth(user["token"]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["strategy"] == "popular" and len(body["items"]) <= 3
    assert {"movie", "score", "reasons"} <= set(body["items"][0])


def test_recommendations_by_taste(user, recommender):
    h = auth(user["token"])
    first = client.get("/api/movies", headers=h).json()[0]
    client.post("/api/library", json={"movie_id": first["id"]}, headers=h)
    body = client.get("/api/recommendations", headers=h).json()
    assert body["strategy"] == "content_based"
    assert first["id"] not in [i["movie"]["id"] for i in body["items"]]
    client.delete(f"/api/library/{first['id']}", headers=h)


def test_similar_and_admin_access(user, admin, recommender):
    h = auth(user["token"])
    mid = client.get("/api/movies", headers=h).json()[0]["id"]
    r = client.get(f"/api/movies/{mid}/similar", headers=h)
    assert r.status_code == 200 and r.json()["strategy"] == "similar"
    assert client.get("/api/movies/999999/similar", headers=h).status_code == 404
    assert client.get(f"/api/users/{user['id']}/recommendations", headers=h).status_code == 403
    assert client.get(f"/api/users/{user['id']}/recommendations", headers=auth(admin)).status_code == 200


def test_recommender_unavailable_gives_503(user):
    from app.deps import get_recommender_client
    from app.grpc_client import RecommenderClient

    dead = RecommenderClient("127.0.0.1:1", timeout=0.5)  # там никто не слушает
    app.dependency_overrides[get_recommender_client] = lambda: dead
    try:
        r = client.get("/api/recommendations", headers=auth(user["token"]))
        assert r.status_code == 503
    finally:
        app.dependency_overrides.pop(get_recommender_client, None)
        dead.close()


# ---------------------------------------------------------------------------
# ЛР№4: события, которые API публикует в RabbitMQ
# ---------------------------------------------------------------------------
def test_events_register_and_movie(admin):
    name = "e" + uuid.uuid4().hex[:8]
    r = client.post("/api/auth/register", json={"username": name, "email": f"{name}@ex.com", "password": "secret1"})
    assert EVENTS.of_type("user.registered")[-1].username == name

    r = client.post("/api/movies", json={"title": "Событийный", "genres": ["Тест"]}, headers=auth(admin))
    mid = r.json()["id"]
    e = EVENTS.of_type("movie.created")[-1]
    assert e.movie_id == mid and e.genres == ["Тест"]
    client.delete(f"/api/movies/{mid}", headers=auth(admin))


def test_events_playlists(user):
    h = auth(user["token"])
    m1, m2 = [m["id"] for m in client.get("/api/movies", headers=h).json()[:2]]
    pid = client.post("/api/playlists", json={"name": "Ev", "movie_ids": [m1]}, headers=h).json()["id"]

    other = "s" + uuid.uuid4().hex[:8]
    client.post("/api/auth/register", json={"username": other, "email": f"{other}@ex.com", "password": "secret1"})
    ho = auth(login(other, "secret1"))

    before = len(EVENTS.of_type("playlist.saved"))
    client.put(f"/api/playlists/{pid}/save", headers=ho)
    client.put(f"/api/playlists/{pid}/save", headers=ho)  # повтор — без события
    saved = EVENTS.of_type("playlist.saved")
    assert len(saved) == before + 1 and saved[-1].owner_id == user["id"] and saved[-1].saved_by_username == other

    before = len(EVENTS.of_type("playlist.movie_added"))
    client.put(f"/api/playlists/{pid}/movies/{m2}", headers=h)
    client.put(f"/api/playlists/{pid}/movies/{m2}", headers=h)  # повтор — без события
    added = EVENTS.of_type("playlist.movie_added")
    assert len(added) == before + 1 and added[-1].movie_id == m2
    assert added[-1].subscriber_ids == [EVENTS.of_type("playlist.saved")[-1].saved_by_id]

    client.delete(f"/api/playlists/{pid}", headers=h)
