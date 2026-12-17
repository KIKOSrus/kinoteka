import sys

import grpc

from protos import recommender_pb2 as pb2
from protos import recommender_pb2_grpc as pb2_grpc

ADDR = sys.argv[1] if len(sys.argv) > 1 else "localhost:50051"


def movie(id_, title, genres, director, year, popularity=0):
    return pb2.Movie(id=id_, title=title, genres=genres, director=director,
                     release_year=year, popularity=popularity)


CATALOG = [
    movie(1, "Матрица", ["Фантастика", "Боевик"], "Лана и Лилли Вачовски", 1999, 3),
    movie(2, "Интерстеллар", ["Фантастика", "Драма"], "Кристофер Нолан", 2014, 2),
    movie(3, "Начало", ["Фантастика", "Боевик"], "Кристофер Нолан", 2010, 1),
    movie(4, "Престиж", ["Драма", "Триллер", "Фантастика"], "Кристофер Нолан", 2006, 0),
    movie(5, "Крёстный отец", ["Криминал", "Драма"], "Фрэнсис Форд Коппола", 1972, 4),
    movie(6, "Прибытие", ["Фантастика", "Драма"], "Дени Вильнёв", 2016, 1),
]


def show(title, resp):
    print(f"\n=== {title}: strategy={pb2.Strategy.Name(resp.strategy)}")
    if resp.top_genres:
        print("    профиль:", ", ".join(f"{g.name} {g.weight:.2f}" for g in resp.top_genres))
    for item in resp.items:
        print(f"  #{item.movie_id:<3} {item.title:<16} score={item.score:.3f}  ({'; '.join(item.reasons)})")


def main():
    with grpc.insecure_channel(ADDR) as channel:
        stub = pb2_grpc.RecommenderStub(channel)
        meta = [("x-request-id", "demo")]

        req = pb2.RecommendRequest(user_id=42, limit=3, candidates=CATALOG)
        req.history.add(movie=CATALOG[1], source=pb2.LIBRARY)       # Интерстеллар
        req.history.add(movie=CATALOG[0], source=pb2.SAVED_PLAYLIST)  # Матрица
        print(f"Recommend: запрос {req.ByteSize()} байт protobuf -> {ADDR}")
        show("Recommend (есть история)", stub.Recommend(req, timeout=3, metadata=meta))

        show("Recommend (новый пользователь)",
             stub.Recommend(pb2.RecommendRequest(user_id=43, limit=3, candidates=CATALOG),
                            timeout=3, metadata=meta))

        show("FindSimilar («Начало»)",
             stub.FindSimilar(pb2.SimilarRequest(target=CATALOG[2], candidates=CATALOG, limit=3),
                              timeout=3, metadata=meta))

        try:
            stub.Recommend(pb2.RecommendRequest(user_id=1, limit=1000), timeout=3)
        except grpc.RpcError as err:
            print(f"\n=== Ошибка валидации: {err.code().name}: {err.details()}")


if __name__ == "__main__":
    main()
