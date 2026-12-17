import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parent


def migrate() -> None:
    print("[bootstrap] alembic upgrade head", flush=True)
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")


def seed() -> None:
    from app.crud import get_user_by_username
    from app.database import get_session

    import seed as seed_base
    import seed_lab3

    session = get_session()
    try:
        has_data = get_user_by_username(session, "admin") is not None
    finally:
        session.close()

    if has_data:
        print("[bootstrap] базовые тестовые данные уже есть — seed.py пропущен", flush=True)
    else:
        print("[bootstrap] БД пустая — запускаю seed.py", flush=True)
        seed_base.main()
    print("[bootstrap] seed_lab3.py", flush=True)
    seed_lab3.main()


def main() -> None:
    migrate()
    if os.getenv("SEED_DEMO_DATA", "0").lower() in ("1", "true", "yes"):
        seed()
    else:
        print("[bootstrap] SEED_DEMO_DATA выключен — тестовые данные не добавляются", flush=True)
    print("[bootstrap] готово", flush=True)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    main()
