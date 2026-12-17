import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from app.security import create_access_token  # noqa: E402
from notifier.main import app, manager  # noqa: E402

client = TestClient(app)


def test_welcome_and_ping():
    token, _ = create_access_token(2, "user", "alice")
    with client.websocket_connect(f"/ws?token={token}") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "welcome" and hello["user_id"] == 2 and hello["username"] == "alice"
        assert client.get("/stats").json()["connected"] == 1
        ws.send_text("ping")
        assert ws.receive_json() == {"type": "pong"}
    assert manager.stats()["connected"] == 0


@pytest.mark.parametrize("query", ["", "?token=garbage"])
def test_bad_token(query):
    with client.websocket_connect(f"/ws{query}") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error" and msg["code"] == 4401
