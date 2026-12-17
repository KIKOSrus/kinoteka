"""Рекомендации (ЛР№3).

Сервис API-слоя: собирает из БД историю пользователя и каталог, вызывает
gRPC Recommender Service и превращает его ответ в DTO для HTTP.
Сам алгоритм живёт в отдельном процессе (recommender/), здесь его нет.
"""
from app import schemas
from app.exceptions import NotFoundError
from app.grpc_client import LIBRARY, OWN_PLAYLIST, SAVED_PLAYLIST, STRATEGY_NAMES, RecommenderClient
from app.models import Movie, User
from app.repositories import LibraryRepository, MovieRepository, PlaylistRepository


class RecommendationService:
    def __init__(
        self,
        client: RecommenderClient,
        movies: MovieRepository,
        library: LibraryRepository,
        playlists: PlaylistRepository,
    ):
        self.client = client
        self.movies = movies
        self.library = library
        self.playlists = playlists

    def _history(self, user: User) -> list[tuple[Movie, int]]:
        history = [(m, LIBRARY) for m in self.library.list_all(user.id)]
        for playlist in self.playlists.list_all(owner_id=user.id):
            history += [(m, OWN_PLAYLIST) for m in playlist.movies]
        for playlist in self.playlists.saved(user.id):
            history += [(m, SAVED_PLAYLIST) for m in playlist.movies]
        return history

    @staticmethod
    def _to_dto(response, catalog: list[Movie]) -> schemas.RecommendationsOut:
        by_id = {m.id: m for m in catalog}
        return schemas.RecommendationsOut(
            strategy=STRATEGY_NAMES.get(response.strategy, "content_based"),
            top_genres=[schemas.GenreWeightOut(name=g.name, weight=g.weight) for g in response.top_genres],
            items=[
                schemas.RecommendationOut(
                    movie=schemas.MovieOut.model_validate(by_id[item.movie_id]),
                    score=item.score,
                    reasons=list(item.reasons),
                )
                for item in response.items
                if item.movie_id in by_id
            ],
        )

    def for_user(self, user: User, limit: int) -> schemas.RecommendationsOut:
        catalog = self.movies.list_catalog()
        response = self.client.recommend(
            user_id=user.id,
            history=self._history(user),
            candidates=catalog,
            popularity=self.movies.popularity(),
            limit=limit,
        )
        return self._to_dto(response, catalog)

    def similar(self, movie_id: int, limit: int) -> schemas.RecommendationsOut:
        target = self.movies.get(movie_id)
        if target is None:
            raise NotFoundError("Фильм не найден")
        catalog = self.movies.list_catalog()
        response = self.client.find_similar(target, catalog, self.movies.popularity(), limit)
        return self._to_dto(response, catalog)
