class DomainError(Exception):

    status_code = 400

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class NotFoundError(DomainError):
    status_code = 404


class ConflictError(DomainError):
    status_code = 409


class AuthError(DomainError):
    status_code = 401


class ForbiddenError(DomainError):
    status_code = 403


class ServiceUnavailableError(DomainError):
    """Внешний сервис (gRPC Recommender) недоступен или не ответил вовремя."""
    status_code = 503


class UpstreamError(DomainError):
    """Внешний сервис ответил ошибкой."""
    status_code = 502
