from src.exceptions import AppError, ConflictError, ForbiddenError, NotFoundError


class NoModelAvailable(ConflictError):  # noqa: N818
    def __init__(self, message: str = "No active model available for scoring.") -> None:
        super().__init__(message, code="NO_MODEL_AVAILABLE")


class EmptyBatch(AppError):  # noqa: N818
    def __init__(self, message: str = "customer_ids list must not be empty.") -> None:
        super().__init__(message, code="EMPTY_BATCH", status_code=400)


class BatchNotFound(NotFoundError):  # noqa: N818
    def __init__(self, message: str = "Prediction batch not found.") -> None:
        super().__init__(message, code="BATCH_NOT_FOUND")


class BatchNotOwned(ForbiddenError):  # noqa: N818
    def __init__(self, message: str = "You do not have access to this prediction batch.") -> None:
        super().__init__(message, code="BATCH_NOT_OWNED")


class BatchNotReady(ConflictError):  # noqa: N818
    def __init__(
        self, message: str = "Batch results are not available yet. Status must be 'completed'."
    ) -> None:
        super().__init__(message, code="BATCH_NOT_READY")
