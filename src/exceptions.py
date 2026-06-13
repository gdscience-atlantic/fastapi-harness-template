class AppError(Exception):
    def __init__(self, message: str, code: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class NotFoundError(AppError):
    def __init__(self, message: str, code: str = "NOT_FOUND") -> None:
        super().__init__(message, code, status_code=404)


class ConflictError(AppError):
    def __init__(self, message: str, code: str = "CONFLICT") -> None:
        super().__init__(message, code, status_code=409)


class ForbiddenError(AppError):
    def __init__(self, message: str, code: str = "FORBIDDEN") -> None:
        super().__init__(message, code, status_code=403)


class UnauthorizedError(AppError):
    def __init__(self, message: str, code: str = "UNAUTHORIZED") -> None:
        super().__init__(message, code, status_code=401)


class ValidationError(AppError):
    def __init__(self, message: str, code: str = "VALIDATION_ERROR") -> None:
        super().__init__(message, code, status_code=422)


class ModelNotAvailableError(AppError):
    def __init__(self, message: str, code: str = "MODEL_NOT_AVAILABLE") -> None:
        super().__init__(message, code, status_code=503)
