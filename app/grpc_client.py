"""gRPC-клиент к Recommender Service (ЛР№3).

API Service вызывает этот клиент в процессе обработки HTTP-запроса:
    HTTP GET /api/recommendations
      -> RecommendationService (собирает данные из БД)
      -> RecommenderClient.recommend()  ==gRPC/protobuf==>  recommender/server.py
      <- RecommendResponse
      -> JSON-ответ клиенту

Канал (grpc.Channel) создаётся один раз на процесс и переиспользуется:
он сам держит HTTP/2-соединение и переподключается при обрывах.
"""
from __future__ import annotations

import logging
import time
import uuid
from typing import Iterable

import grpc

try:
    from protos import recommender_pb2 as pb2
    from protos import recommender_pb2_grpc as pb2_grpc
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        "Не найден сгенерированный gRPC-код. Выполните из корня проекта:  python gen_proto.py"
    ) from exc

from app.exceptions import DomainError, ServiceUnavailableError, UpstreamError
from app.models import Movie

log = logging.getLogger("kinoteka.grpc")

# Источники истории пользователя (значения enum Source из .proto)
LIBRARY = pb2.LIBRARY
OWN_PLAYLIST = pb2.OWN_PLAYLIST
SAVED_PLAYLIST = pb2.SAVED_PLAYLIST

STRATEGY_NAMES = {
    pb2.CONTENT_BASED: "content_based",
    pb2.POPULAR: "popular",
    pb2.SIMILAR: "similar",
}


def movie_to_pb(movie: Movie, popularity: dict[int, int]) -> "pb2.Movie":
    """ORM-модель -> protobuf-сообщение. Пустые optional-поля просто не задаём."""
    msg = pb2.Movie(
        id=movie.id,
        title=movie.title,
        genres=[g.name for g in movie.genres],
        popularity=popularity.get(movie.id, 0),
    )
    if movie.director:
        msg.director = movie.director
    if movie.release_year:
        msg.release_year = movie.release_year
    return msg


class RecommenderClient:
    def __init__(self, address: str, timeout: float):
        self.address = address
        self.timeout = timeout
        self._channel = grpc.insecure_channel(address)
        self._stub = pb2_grpc.RecommenderStub(self._channel)

    # --- публичные методы ---------------------------------------------------
    def recommend(
        self,
        user_id: int,
        history: Iterable[tuple[Movie, int]],
        candidates: list[Movie],
        popularity: dict[int, int],
        limit: int,
    ) -> "pb2.RecommendResponse":
        request = pb2.RecommendRequest(user_id=user_id, limit=limit)
        for movie, source in history:
            request.history.add(movie=movie_to_pb(movie, popularity), source=source)
        request.candidates.extend(movie_to_pb(m, popularity) for m in candidates)
        return self._call("Recommend", self._stub.Recommend, request)

    def find_similar(
        self, target: Movie, candidates: list[Movie], popularity: dict[int, int], limit: int
    ) -> "pb2.RecommendResponse":
        request = pb2.SimilarRequest(
            target=movie_to_pb(target, popularity),
            candidates=[movie_to_pb(m, popularity) for m in candidates],
            limit=limit,
        )
        return self._call("FindSimilar", self._stub.FindSimilar, request)

    def close(self) -> None:
        self._channel.close()

    # --- общий код вызова: метаданные, deadline, логирование, ошибки -------
    def _call(self, name: str, rpc, request):
        request_id = uuid.uuid4().hex[:8]
        log.info("[%s] --> gRPC %s @ %s (%d bytes protobuf)", request_id, name, self.address, request.ByteSize())
        start = time.perf_counter()
        try:
            response = rpc(request, timeout=self.timeout, metadata=[("x-request-id", request_id)])
        except grpc.RpcError as err:
            ms = (time.perf_counter() - start) * 1000
            code = err.code()
            log.warning("[%s] <-- gRPC %s FAILED: %s %s (%.1f ms)", request_id, name, code.name, err.details(), ms)
            if code in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
                raise ServiceUnavailableError("Сервис рекомендаций временно недоступен")
            if code == grpc.StatusCode.INVALID_ARGUMENT:
                raise DomainError(err.details() or "Некорректный запрос к сервису рекомендаций")
            raise UpstreamError(f"Ошибка сервиса рекомендаций: {code.name}")
        ms = (time.perf_counter() - start) * 1000
        log.info("[%s] <-- gRPC %s OK: %d items, strategy=%s (%.1f ms)", request_id, name,
                 len(response.items), STRATEGY_NAMES.get(response.strategy, "?"), ms)
        return response
