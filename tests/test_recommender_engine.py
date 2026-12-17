from recommender.engine import (
    LIBRARY, SAVED_PLAYLIST, MovieInfo, Strategy, build_profile, recommend, similar,
)

MATRIX = MovieInfo(1, "Матрица", ("Фантастика", "Боевик"), "Вачовски", 1999, 3)
INTERSTELLAR = MovieInfo(2, "Интерстеллар", ("Фантастика", "Драма"), "Нолан", 2014, 2)
INCEPTION = MovieInfo(3, "Начало", ("Фантастика", "Боевик"), "Нолан", 2010, 1)
GODFATHER = MovieInfo(4, "Крёстный отец", ("Криминал", "Драма"), "Коппола", 1972, 5)
WESTERN = MovieInfo(5, "Вестерн", ("Вестерн",), None, None, 0)
CATALOG = [MATRIX, INTERSTELLAR, INCEPTION, GODFATHER, WESTERN]


def test_profile_weights_and_dedup():
    p = build_profile([(INTERSTELLAR, LIBRARY), (INTERSTELLAR, SAVED_PLAYLIST), (MATRIX, SAVED_PLAYLIST)])
    assert abs(sum(p.genres.values()) - 1) < 1e-9
    assert p.top_genres(1)[0][0] == "Фантастика"
    assert p.directors["Нолан"] == 1.0 and p.directors["Вачовски"] == 0.5


def test_recommend_excludes_seen_and_ranks_by_taste():
    r = recommend([(INTERSTELLAR, LIBRARY), (MATRIX, LIBRARY)], CATALOG, limit=2)
    ids = [s.movie.id for s in r.items]
    assert r.strategy is Strategy.CONTENT_BASED
    assert 1 not in ids and 2 not in ids
    assert ids[0] == INCEPTION.id  # фантастика + боевик + Нолан
    assert any("Нолан" in reason for reason in r.items[0].reasons)


def test_recommend_pads_with_popular():
    r = recommend([(WESTERN, LIBRARY)], CATALOG, limit=3)
    # по вкусу подходит ничего (вестернов больше нет) -> добито популярными
    assert [s.movie.id for s in r.items] == [GODFATHER.id, MATRIX.id, INTERSTELLAR.id]


def test_cold_start_popular():
    r = recommend([], CATALOG, limit=2)
    assert r.strategy is Strategy.POPULAR
    assert [s.movie.id for s in r.items] == [GODFATHER.id, MATRIX.id]
    assert r.items[0].score == 1.0


def test_similar():
    r = similar(INCEPTION, CATALOG, limit=10)
    ids = [s.movie.id for s in r.items]
    assert INCEPTION.id not in ids and WESTERN.id not in ids
    assert ids[0] in (MATRIX.id, INTERSTELLAR.id)
    assert r.strategy is Strategy.SIMILAR
