from src.exceptions import AppError


class InvalidFile(AppError):  # noqa: N818
    def __init__(self, message: str = "File is not a valid CSV or cannot be parsed") -> None:
        super().__init__(message, code="INVALID_FILE", status_code=400)


class MissingColumns(AppError):  # noqa: N818
    def __init__(self, missing: list[str]) -> None:
        cols = ", ".join(missing)
        super().__init__(
            f"Missing required columns: {cols}", code="MISSING_COLUMNS", status_code=400
        )


class EmptyFile(AppError):  # noqa: N818
    def __init__(self) -> None:
        super().__init__("CSV contains no data rows", code="EMPTY_FILE", status_code=400)
