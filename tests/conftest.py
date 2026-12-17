import pytest


@pytest.fixture(scope="session")
def grpc_addr():
    grpc = pytest.importorskip("grpc")
    pytest.importorskip("protos.recommender_pb2_grpc", reason="выполните: python gen_proto.py")
    from concurrent import futures

    from protos import recommender_pb2_grpc as pb2_grpc
    from recommender.server import LoggingInterceptor, RecommenderServicer

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=4), interceptors=[LoggingInterceptor()])
    pb2_grpc.add_RecommenderServicer_to_server(RecommenderServicer(), server)
    port = server.add_insecure_port("127.0.0.1:0")  # 0 — ОС выберет свободный порт
    server.start()
    yield f"127.0.0.1:{port}"
    server.stop(None)
