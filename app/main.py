import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.database import engine

from app.exceptions import AuthError, DomainError
from app.routers import auth, library, movies, playlists, recommendations, users

# Логи приложения (в т.ч. вызовы gRPC) — в stdout, рядом с логами Gunicorn
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")

app = FastAPI(
    title="Кинотека API",
    version="5.0.0",
    description=(
        "REST API для каталога фильмов, личных библиотек и плейлистов. Аутентификация — JWT (Bearer). "
        "Рекомендации вычисляет отдельный gRPC-сервис (ЛР№3)."
    ),
)


@app.exception_handler(DomainError)
async def domain_error_handler(_: Request, exc: DomainError):
    headers = {"WWW-Authenticate": "Bearer"} if isinstance(exc, AuthError) else None
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=headers)


@app.get("/health", tags=["service"])
def health():
    """Живость сервиса + доступность БД. Используется healthcheck'ом Docker (ЛР№5)."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(status_code=503, content={"status": "degraded", "db": "unavailable"})
    return {"status": "ok", "db": "ok"}


for r in (auth.router, users.router, movies.router, recommendations.router, library.router, playlists.router):
    app.include_router(r, prefix="/api")
