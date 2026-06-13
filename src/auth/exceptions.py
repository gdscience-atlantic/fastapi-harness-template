from src.auth.constants import AuthErrorCode
from src.exceptions import AppError


class InvalidCredentials(AppError):  # noqa: N818
    def __init__(self) -> None:
        super().__init__(
            message="Invalid email or password",
            code=AuthErrorCode.INVALID_CREDENTIALS,
            status_code=401,
        )


class NotAuthenticated(AppError):  # noqa: N818
    def __init__(self) -> None:
        super().__init__(
            message="Authentication required",
            code=AuthErrorCode.NOT_AUTHENTICATED,
            status_code=401,
        )


class InsufficientRole(AppError):  # noqa: N818
    def __init__(self) -> None:
        super().__init__(
            message="Insufficient permissions for this operation",
            code=AuthErrorCode.INSUFFICIENT_ROLE,
            status_code=403,
        )
