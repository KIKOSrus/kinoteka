import uuid
from datetime import datetime, timezone
from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, TypeAdapter

EXCHANGE = "kinoteka.events"  # topic exchange


def _new_id() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class BaseEvent(BaseModel):
    event_id: str = Field(default_factory=_new_id)
    occurred_at: datetime = Field(default_factory=_now)

    @property
    def routing_key(self) -> str:
        return self.type  # type: ignore[attr-defined]


class UserRegistered(BaseEvent):
    """Зарегистрировался новый пользователь."""
    type: Literal["user.registered"] = "user.registered"
    user_id: int
    username: str


class MovieCreated(BaseEvent):
    """Администратор добавил фильм в каталог."""
    type: Literal["movie.created"] = "movie.created"
    movie_id: int
    title: str
    release_year: int | None = None
    genres: list[str] = []
    created_by: int


class PlaylistSaved(BaseEvent):
    """Пользователь сохранил себе чужой плейлист."""
    type: Literal["playlist.saved"] = "playlist.saved"
    playlist_id: int
    playlist_name: str
    owner_id: int
    saved_by_id: int
    saved_by_username: str


class PlaylistMovieAdded(BaseEvent):
    """В плейлист добавлен фильм. subscriber_ids — кто сохранил этот плейлист."""
    type: Literal["playlist.movie_added"] = "playlist.movie_added"
    playlist_id: int
    playlist_name: str
    movie_id: int
    movie_title: str
    added_by_id: int
    subscriber_ids: list[int] = []


# Дискриминированное объединение: Pydantic по полю `type` сам выбирает нужный класс
Event = Annotated[
    Union[UserRegistered, MovieCreated, PlaylistSaved, PlaylistMovieAdded],
    Field(discriminator="type"),
]
_adapter: TypeAdapter = TypeAdapter(Event)


def parse_event(raw: bytes | str) -> BaseEvent:
    """JSON -> объект события. Бросает ValueError (pydantic.ValidationError) на мусоре."""
    return _adapter.validate_json(raw)
