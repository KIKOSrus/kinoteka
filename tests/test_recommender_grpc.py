import pytest

grpc = pytest.importorskip("grpc")
pb2 = pytest.importorskip("protos.recommender_pb2", reason="выполните: python gen_proto.py")
from protos import recommender_pb2_grpc as pb2_grpc  # noqa: E402


def m(id_, title, genres, director=None, year=None, pop=0):
    msg = pb2.Movie(id=id_, title=title, genres=genres, popularity=pop)
    if director:
        msg.director = director
    if year:
        msg.release_year = year
    return msg


CATALOG = [
    m(1, "Матрица", ["Фантастика", "Боевик"], "Вачовски", 1999, 3),
    m(2, "Интерстеллар", ["Фантастика", "Драма"], "Нолан", 2014, 2),
    m(3, "Начало", ["Фантастика", "Боевик"], "Нолан", 2010, 1),
    m(4, "Крёстный отец", ["Криминал", "Драма"], "Коппола", 1972, 5),
]


@pytest.fixture
def stub(grpc_addr):
    with grpc.insecure_channel(grpc_addr) as channel:
        yield pb2_grpc.RecommenderStub(channel)


def test_recommend(stub):
    req = pb2.RecommendRequest(user_id=1, limit=2, candidates=CATALOG)
    req.history.add(movie=CATALOG[1], source=pb2.LIBRARY)
    resp = stub.Recommend(req, timeout=3, metadata=[("x-request-id", "test")])
    assert resp.strategy == pb2.CONTENT_BASED
    assert resp.items[0].movie_id == 3 and resp.items[0].reasons
    assert resp.top_genres[0].name in ("Фантастика", "Драма")


def test_cold_start(stub):
    resp = stub.Recommend(pb2.RecommendRequest(user_id=1, candidates=CATALOG), timeout=3)
    assert resp.strategy == pb2.POPULAR
    assert len(resp.items) == 4  # limit=0 -> по умолчанию 5, а фильмов всего 4
    assert resp.items[0].movie_id == 4


def test_optional_fields_absent(stub):
    resp = stub.FindSimilar(pb2.SimilarRequest(target=m(9, "X", ["Драма"]), candidates=CATALOG), timeout=3)
    assert resp.strategy == pb2.SIMILAR
    assert {i.movie_id for i in resp.items} == {2, 4}


def test_invalid_argument(stub):
    with pytest.raises(grpc.RpcError) as err:
        stub.Recommend(pb2.RecommendRequest(limit=1000), timeout=3)
    assert err.value.code() == grpc.StatusCode.INVALID_ARGUMENT
    with pytest.raises(grpc.RpcError) as err:
        stub.FindSimilar(pb2.SimilarRequest(), timeout=3)
    assert err.value.code() == grpc.StatusCode.INVALID_ARGUMENT
