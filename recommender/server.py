from __future__ import annotations

import logging
import os
import signal
import time
from concurrent import futures

import grpc
from dotenv import load_dotenv

try:
    from protos import recommender_pb2 as pb2
    from protos import recommender_pb2_grpc as pb2_grpc
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        "Не найден сгенерированный gRPC-код. Выполните из корня проекта:  python gen_proto.py"
    ) from exc

from recommender import engine

log = logging.getLogger("recommender")

DEFAULT_LIMIT, MAX_LIMIT = 5, 50

SOURCE_FROM_PB = {
    pb2.LIBRARY: engine.LIBRARY,
    pb2.OWN_PLAYLIST: engine.OWN_PLAYLIST,
    pb2.SAVED_PLAYLIST: engine.SAVED_PLAYLIST,
}
STRATEGY_TO_PB = {
    engine.Strategy.CONTENT_BASED: pb2.CONTENT_BASED,
    engine.Strategy.POPULAR: pb2.POPULAR,
    engine.Strategy.SIMILAR: pb2.SIMILAR,
}


# ---------------------------------------------------------------------------
# protobuf <-> dataclass
# ---------------------------------------------------------------------------
def movie_from_pb(m: "pb2.Movie") -> engine.MovieInfo:
    return engine.MovieInfo(
        id=m.id,
        title=m.title,
        genres=tuple(m.genres),
        # optional-поля: HasField отличает «не задано» от пустой строки / нуля
        director=m.director if m.HasField("director") else None,
        release_year=m.release_year if m.HasField("release_year") else None,
        popularity=m.popularity,
    )


def result_to_pb(result: engine.Result) -> "pb2.RecommendResponse":
    resp = pb2.RecommendResponse(strategy=STRATEGY_TO_PB[result.strategy])
    for s in result.items:
        resp.items.add(movie_id=s.movie.id, title=s.movie.title, score=s.score, reasons=s.reasons)
    if result.profile is not None:
        for name, weight in result.profile.top_genres():
            resp.top_genres.add(name=name, weight=round(weight, 3))
    return resp


def _limit(value: int, context: grpc.ServicerContext) -> int:
    if value < 0 or value > MAX_LIMIT:
        context.abort(grpc.StatusCode.INVALID_ARGUMENT, f"limit должен быть от 0 до {MAX_LIMIT}")
    return value or DEFAULT_LIMIT


def _request_id(context: grpc.ServicerContext) -> str:
    return dict(context.invocation_metadata()).get("x-request-id", "-")


# ---------------------------------------------------------------------------
# Реализация сервиса из .proto
# ---------------------------------------------------------------------------
class RecommenderServicer(pb2_grpc.RecommenderServicer):
    def Recommend(self, request: "pb2.RecommendRequest", context):
        rid = _request_id(context)
        limit = _limit(request.limit, context)
        history = [(movie_from_pb(h.movie), SOURCE_FROM_PB.get(h.source, engine.SAVED_PLAYLIST))
                   for h in request.history]
        candidates = [movie_from_pb(m) for m in request.candidates]
        log.info("[%s] Recommend: user_id=%d, history=%d, candidates=%d, limit=%d",
                 rid, request.user_id, len(history), len(candidates), limit)

        result = engine.recommend(history, candidates, limit)

        log.info("[%s]   strategy=%s, top_genres=%s", rid, result.strategy.value,
                 [f"{g}:{w:.2f}" for g, w in result.profile.top_genres()] if result.profile else [])
        for s in result.items:
            log.info("[%s]   -> #%d «%s» score=%.3f (%s)", rid, s.movie.id, s.movie.title, s.score,
                     "; ".join(s.reasons))
        return result_to_pb(result)

    def FindSimilar(self, request: "pb2.SimilarRequest", context):
        rid = _request_id(context)
        if not request.HasField("target"):
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "не передан target")
        limit = _limit(request.limit, context)
        target = movie_from_pb(request.target)
        candidates = [movie_from_pb(m) for m in request.candidates]
        log.info("[%s] FindSimilar: target=#%d «%s», candidates=%d, limit=%d",
                 rid, target.id, target.title, len(candidates), limit)

        result = engine.similar(target, candidates, limit)

        for s in result.items:
            log.info("[%s]   -> #%d «%s» score=%.3f (%s)", rid, s.movie.id, s.movie.title, s.score,
                     "; ".join(s.reasons))
        return result_to_pb(result)


# ---------------------------------------------------------------------------
# Перехватчик (interceptor): логирует каждый вызов — метод, клиент, время, статус
# ---------------------------------------------------------------------------
class LoggingInterceptor(grpc.ServerInterceptor):
    def intercept_service(self, continuation, handler_call_details):
        handler = continuation(handler_call_details)
        if handler is None or handler.unary_unary is None:
            return handler
        method = handler_call_details.method
        inner = handler.unary_unary

        def wrapper(request, context):
            start = time.perf_counter()
            status = "OK"
            try:
                return inner(request, context)
            except Exception:
                status = "ERROR"
                raise
            finally:
                ms = (time.perf_counter() - start) * 1000
                log.info("<-- %s from %s: %s, %.1f ms, %d bytes in",
                         method, context.peer(), status, ms, request.ByteSize())

        return grpc.unary_unary_rpc_method_handler(
            wrapper,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )


def serve() -> None:
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
    port = int(os.getenv("RECOMMENDER_PORT", "50051"))
    workers = int(os.getenv("RECOMMENDER_WORKERS", "10"))

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=workers),
                         interceptors=[LoggingInterceptor()])
    pb2_grpc.add_RecommenderServicer_to_server(RecommenderServicer(), server)
    server.add_insecure_port(f"0.0.0.0:{port}")
    server.start()
    log.info("Recommender gRPC-сервер запущен на порту %d (потоков: %d)", port, workers)

    # Корректная остановка по Ctrl+C / docker stop
    def stop(*_):
        log.info("Остановка сервера...")
        server.stop(grace=5)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    server.wait_for_termination()


if __name__ == "__main__":
    serve()
