
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable


@dataclass(frozen=True)
class Audience:
    """Кому доставить уведомление."""
    everyone: bool = False
    user_ids: frozenset[int] = frozenset()
    roles: frozenset[str] = frozenset()
    exclude: frozenset[int] = frozenset()  # например, автор действия

    def matches(self, user_id: int, role: str) -> bool:
        if user_id in self.exclude:
            return False
        return self.everyone or user_id in self.user_ids or role in self.roles

    def describe(self) -> str:
        parts = ["все"] if self.everyone else []
        if self.user_ids:
            parts.append("users=" + ",".join(map(str, sorted(self.user_ids))))
        if self.roles:
            parts.append("roles=" + ",".join(sorted(self.roles)))
        if self.exclude:
            parts.append("кроме " + ",".join(map(str, sorted(self.exclude))))
        return " ".join(parts) or "никто"


@dataclass
class Notification:
    kind: str          # тип исходного события
    title: str
    text: str
    data: dict = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_message(self) -> dict:
        return {"type": "notification", "id": self.id, "kind": self.kind, "title": self.title,
                "text": self.text, "data": self.data, "created_at": self.created_at}


Planned = list[tuple[Notification, Audience]]


# ---------------------------------------------------------------------------
# Обработчики по типам событий
# ---------------------------------------------------------------------------
def _user_registered(e) -> Planned:
    n = Notification(e.type, "Новый пользователь",
                     f"Зарегистрировался пользователь {e.username} (id={e.user_id})",
                     {"user_id": e.user_id})
    return [(n, Audience(roles=frozenset({"admin"})))]


def _movie_created(e) -> Planned:
    year = f" ({e.release_year})" if e.release_year else ""
    genres = f" · {', '.join(e.genres)}" if e.genres else ""
    n = Notification(e.type, "Новый фильм в каталоге", f"«{e.title}»{year}{genres}",
                     {"movie_id": e.movie_id})
    return [(n, Audience(everyone=True, exclude=frozenset({e.created_by})))]


def _playlist_saved(e) -> Planned:
    if e.owner_id == e.saved_by_id:
        return []
    n = Notification(e.type, "Ваш плейлист сохранили",
                     f"{e.saved_by_username} добавил(а) себе ваш плейлист «{e.playlist_name}»",
                     {"playlist_id": e.playlist_id, "user_id": e.saved_by_id})
    return [(n, Audience(user_ids=frozenset({e.owner_id})))]


def _playlist_movie_added(e) -> Planned:
    subscribers = frozenset(e.subscriber_ids) - {e.added_by_id}
    if not subscribers:
        return []
    n = Notification(e.type, "Обновление плейлиста",
                     f"В сохранённый плейлист «{e.playlist_name}» добавлен фильм «{e.movie_title}»",
                     {"playlist_id": e.playlist_id, "movie_id": e.movie_id})
    return [(n, Audience(user_ids=subscribers))]


HANDLERS: dict[str, Callable] = {
    "user.registered": _user_registered,
    "movie.created": _movie_created,
    "playlist.saved": _playlist_saved,
    "playlist.movie_added": _playlist_movie_added,
}


def build_notifications(event) -> Planned:
    handler = HANDLERS.get(event.type)
    return handler(event) if handler else []
