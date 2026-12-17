import pytest

pytest.importorskip("pydantic")
from shared.events import MovieCreated, PlaylistMovieAdded, parse_event  # noqa: E402


def test_roundtrip_and_discriminator():
    e = MovieCreated(movie_id=1, title="Дюна", release_year=2021, genres=["Фантастика"], created_by=1)
    raw = e.model_dump_json()
    back = parse_event(raw)
    assert type(back) is MovieCreated and back == e and back.routing_key == "movie.created"

    e2 = PlaylistMovieAdded(playlist_id=1, playlist_name="p", movie_id=2, movie_title="m",
                            added_by_id=3, subscriber_ids=[4])
    assert type(parse_event(e2.model_dump_json().encode())) is PlaylistMovieAdded


def test_garbage_rejected():
    for raw in (b"not json", b'{"type": "nope"}', b'{"type": "movie.created"}'):
        with pytest.raises(ValueError):
            parse_event(raw)
