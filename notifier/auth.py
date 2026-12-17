
from dataclasses import dataclass

import jwt

from notifier.config import JWT_ALGORITHM, SECRET_KEY


class AuthError(Exception):
    pass


@dataclass(frozen=True)
class Identity:
    user_id: int
    role: str
    username: str | None = None


def identity_from_token(token: str | None) -> Identity:
    if not token:
        raise AuthError("Не передан токен: подключайтесь к /ws?token=<JWT>")
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALGORITHM])
        return Identity(int(payload["sub"]), payload.get("role", "user"), payload.get("username"))
    except jwt.ExpiredSignatureError:
        raise AuthError("Токен просрочен — войдите заново")
    except (jwt.PyJWTError, KeyError, ValueError):
        raise AuthError("Недействительный токен")
