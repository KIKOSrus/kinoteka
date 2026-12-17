import asyncio
from types import SimpleNamespace as E

from notifier.auth import Identity
from notifier.manager import ConnectionManager
from notifier.notifications import Audience, build_notifications


class FakeWS:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    async def send_json(self, data):
        if self.fail:
            raise ConnectionError("клиент отвалился")
        self.sent.append(data)


def test_audience():
    a = Audience(everyone=True, exclude=frozenset({1}))
    assert a.matches(2, "user") and not a.matches(1, "admin")
    assert Audience(roles=frozenset({"admin"})).matches(5, "admin")
    assert not Audience(user_ids=frozenset({3})).matches(4, "user")


def test_build_movie_created():
    [(n, aud)] = build_notifications(E(type="movie.created", movie_id=7, title="Дюна", release_year=2021,
                                       genres=["Фантастика"], created_by=1))
    assert "Дюна" in n.text and "2021" in n.text
    assert aud.everyone and 1 in aud.exclude


def test_build_playlist_events():
    [(n, aud)] = build_notifications(E(type="playlist.saved", playlist_id=1, playlist_name="Нолан",
                                       owner_id=2, saved_by_id=3, saved_by_username="bob"))
    assert aud.user_ids == {2} and "bob" in n.text
    # сам себе — не уведомляем
    assert build_notifications(E(type="playlist.saved", playlist_id=1, playlist_name="x",
                                 owner_id=2, saved_by_id=2, saved_by_username="a")) == []
    [(n, aud)] = build_notifications(E(type="playlist.movie_added", playlist_id=1, playlist_name="Нолан",
                                       movie_id=5, movie_title="Престиж", added_by_id=2, subscriber_ids=[2, 3, 4]))
    assert aud.user_ids == {3, 4}
    assert build_notifications(E(type="unknown.event")) == []


def test_manager_delivers_by_audience_and_drops_dead_clients():
    async def scenario():
        m = ConnectionManager()
        alice, bob, admin, dead = FakeWS(), FakeWS(), FakeWS(), FakeWS(fail=False)
        await m.connect(alice, Identity(2, "user", "alice"))
        await m.connect(bob, Identity(3, "user", "bob"))
        await m.connect(admin, Identity(1, "admin", "admin"))
        c_dead = await m.connect(dead, Identity(4, "user", "dead"))
        dead.fail = True
        assert alice.sent[0]["type"] == "welcome"

        [(n, aud)] = build_notifications(E(type="user.registered", user_id=9, username="neo"))
        assert await m.deliver(n, aud) == 1 and admin.sent[-1]["type"] == "notification"
        assert len(alice.sent) == 1  # alice не админ — не получила

        [(n, aud)] = build_notifications(E(type="movie.created", movie_id=1, title="X", release_year=None,
                                           genres=[], created_by=1))
        assert await m.deliver(n, aud) == 2  # alice + bob; admin — автор; dead — упал
        assert m.stats()["connected"] == 3 and c_dead not in m._clients

    asyncio.run(scenario())
