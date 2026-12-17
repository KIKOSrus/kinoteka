import sys
from pathlib import Path

from grpc_tools import protoc

ROOT = Path(__file__).resolve().parent
PROTO = "protos/recommender.proto"

args = [
    "protoc",
    f"-I{ROOT}",
    f"--python_out={ROOT}",
    f"--pyi_out={ROOT}",
    f"--grpc_python_out={ROOT}",
    str(ROOT / PROTO),
]
code = protoc.main(args)
if code != 0:
    sys.exit(f"protoc завершился с кодом {code}")
print(f"OK: сгенерированы protos/recommender_pb2.py, recommender_pb2_grpc.py, recommender_pb2.pyi")
