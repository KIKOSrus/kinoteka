from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum

# Веса источников истории
LIBRARY, OWN_PLAYLIST, SAVED_PLAYLIST = "library", "own_playlist", "saved_playlist"
SOURCE_WEIGHTS = {LIBRARY: 1.0, OWN_PLAYLIST: 0.7, SAVED_PLAYLIST: 0.5}

# Веса компонент итоговой оценки
W_GENRE, W_DIRECTOR, W_YEAR, W_POPULARITY = 0.60, 0.25, 0.10, 0.05
YEAR_WINDOW = 30  # разница в годах, при которой «бонус за год» становится нулевым


class Strategy(str, Enum):
    CONTENT_BASED = "content_based"
    POPULAR = "popular"
    SIMILAR = "similar"


@dataclass(frozen=True)
class MovieInfo:
    id: int
    title: str
    genres: tuple[str, ...] = ()
    director: str | None = None
    release_year: int | None = None
    popularity: int = 0


@dataclass
class TasteProfile:
    genres: dict[str, float] = field(default_factory=dict)     # нормированы: сумма = 1
    directors: dict[str, float] = field(default_factory=dict)  # нормированы: максимум = 1
    avg_year: float | None = None

    @property
    def empty(self) -> bool:
        return not self.genres and not self.directors and self.avg_year is None

    def top_genres(self, n: int = 3) -> list[tuple[str, float]]:
        return sorted(self.genres.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


@dataclass
class Scored:
    movie: MovieInfo
    score: float
    reasons: list[str]


@dataclass
class Result:
    items: list[Scored]
    strategy: Strategy
    profile: TasteProfile | None = None


# ---------------------------------------------------------------------------
# Профиль вкусов
# ---------------------------------------------------------------------------
def build_profile(history: list[tuple[MovieInfo, str]]) -> TasteProfile:
    """history — пары (фильм, источник). Один фильм может встретиться несколько
    раз (например, и в библиотеке, и в плейлисте) — берём максимальный вес."""
    weight_by_movie: dict[int, float] = {}
    movies: dict[int, MovieInfo] = {}
    for movie, source in history:
        w = SOURCE_WEIGHTS.get(source, 0.5)
        if w > weight_by_movie.get(movie.id, 0.0):
            weight_by_movie[movie.id] = w
            movies[movie.id] = movie

    genres: dict[str, float] = defaultdict(float)
    directors: dict[str, float] = defaultdict(float)
    year_sum = year_weight = 0.0
    for movie_id, w in weight_by_movie.items():
        movie = movies[movie_id]
        for g in movie.genres:
            genres[g] += w
        if movie.director:
            directors[movie.director] += w
        if movie.release_year:
            year_sum += movie.release_year * w
            year_weight += w

    total_genres = sum(genres.values())
    max_director = max(directors.values(), default=0.0)
    return TasteProfile(
        genres={g: v / total_genres for g, v in genres.items()} if total_genres else {},
        directors={d: v / max_director for d, v in directors.items()} if max_director else {},
        avg_year=year_sum / year_weight if year_weight else None,
    )


# ---------------------------------------------------------------------------
# Вспомогательное
# ---------------------------------------------------------------------------
def _year_closeness(a: float | None, b: float | None) -> float:
    if a is None or b is None:
        return 0.0
    return max(0.0, 1.0 - abs(a - b) / YEAR_WINDOW)


def _popularity_reason(movie: MovieInfo) -> str:
    return f"популярно: в библиотеках у {movie.popularity} польз." if movie.popularity else "есть в каталоге"


def _popular(candidates: list[MovieInfo], exclude: set[int], limit: int) -> list[Scored]:
    pool = [m for m in candidates if m.id not in exclude]
    pool.sort(key=lambda m: (-m.popularity, -(m.release_year or 0), m.title))
    max_pop = max((m.popularity for m in pool), default=0) or 1
    return [Scored(m, round(m.popularity / max_pop, 3), [_popularity_reason(m)]) for m in pool[:limit]]


# ---------------------------------------------------------------------------
# Публичные функции
# ---------------------------------------------------------------------------
def recommend(history: list[tuple[MovieInfo, str]], candidates: list[MovieInfo], limit: int) -> Result:
    seen = {m.id for m, _ in history}
    profile = build_profile(history)

    if profile.empty:
        return Result(_popular(candidates, seen, limit), Strategy.POPULAR, profile)

    max_pop = max((m.popularity for m in candidates), default=0) or 1
    scored: list[Scored] = []
    for movie in candidates:
        if movie.id in seen:
            continue
        matched = sorted((g for g in movie.genres if g in profile.genres),
                         key=lambda g: -profile.genres[g])
        genre_score = sum(profile.genres[g] for g in matched)          # 0..1
        director_score = profile.directors.get(movie.director or "", 0.0)  # 0..1
        year_score = _year_closeness(movie.release_year, profile.avg_year)
        pop_score = movie.popularity / max_pop

        # Фильм без совпадений по жанру и режиссёру не рекомендуем «по вкусу»
        if genre_score == 0 and director_score == 0:
            continue

        score = (W_GENRE * genre_score + W_DIRECTOR * director_score
                 + W_YEAR * year_score + W_POPULARITY * pop_score)
        reasons = []
        if matched:
            reasons.append("любимые жанры: " + ", ".join(matched))
        if director_score:
            reasons.append(f"режиссёр {movie.director} — уже есть в вашей истории")
        if year_score >= 0.8 and profile.avg_year is not None:
            reasons.append(f"того же периода, что вы обычно смотрите (≈{round(profile.avg_year)})")
        scored.append(Scored(movie, round(score, 3), reasons))

    scored.sort(key=lambda s: (-s.score, s.movie.title))
    items = scored[:limit]

    # Если «по вкусу» подобрать мало — добиваем популярными
    if len(items) < limit:
        taken = seen | {s.movie.id for s in items}
        items += _popular(candidates, taken, limit - len(items))
    return Result(items, Strategy.CONTENT_BASED, profile)


def similar(target: MovieInfo, candidates: list[MovieInfo], limit: int) -> Result:
    target_genres = set(target.genres)
    scored: list[Scored] = []
    for movie in candidates:
        if movie.id == target.id:
            continue
        common = target_genres & set(movie.genres)
        union = target_genres | set(movie.genres)
        jaccard = len(common) / len(union) if union else 0.0
        same_director = bool(target.director) and movie.director == target.director
        year_score = _year_closeness(movie.release_year, target.release_year)
        if not common and not same_director:
            continue

        score = 0.6 * jaccard + 0.3 * same_director + 0.1 * year_score
        reasons = []
        if common:
            reasons.append("общие жанры: " + ", ".join(sorted(common)))
        if same_director:
            reasons.append(f"тот же режиссёр: {movie.director}")
        if year_score >= 0.8:
            reasons.append("снят примерно в то же время")
        scored.append(Scored(movie, round(score, 3), reasons))

    scored.sort(key=lambda s: (-s.score, s.movie.title))
    return Result(scored[:limit], Strategy.SIMILAR)
