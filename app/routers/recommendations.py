"""Эндпоинты рекомендаций (ЛР№3). Результат вычисляет отдельный gRPC-сервис."""
from fastapi import APIRouter, Depends, Query

from app import schemas
from app.deps import AdminUser, CurrentUser, RecommendationSvc, UserSvc, get_current_user

router = APIRouter(tags=["recommendations (gRPC)"])

Limit = Query(5, ge=1, le=50, description="Сколько фильмов вернуть")


@router.get("/recommendations", response_model=schemas.RecommendationsOut)
def my_recommendations(user: CurrentUser, svc: RecommendationSvc, limit: int = Limit):
    """Персональные рекомендации по библиотеке и плейлистам текущего пользователя."""
    return svc.for_user(user, limit)


@router.get("/users/{user_id}/recommendations", response_model=schemas.RecommendationsOut)
def user_recommendations(user_id: int, _: AdminUser, users: UserSvc, svc: RecommendationSvc,
                         limit: int = Limit):
    """Рекомендации для любого пользователя (только admin)."""
    return svc.for_user(users.get(user_id), limit)


@router.get("/movies/{movie_id}/similar", response_model=schemas.RecommendationsOut,
            dependencies=[Depends(get_current_user)])
def similar_movies(movie_id: int, svc: RecommendationSvc, limit: int = Limit):
    """Фильмы, похожие на заданный."""
    return svc.similar(movie_id, limit)
