from src.exceptions import ConflictError, NotFoundError


class NoDataToTrain(ConflictError):  # noqa: N818
    def __init__(self, message: str = "No customer profiles available for training.") -> None:
        super().__init__(message, code="NO_DATA_TO_TRAIN")


class TrainingJobNotFound(NotFoundError):  # noqa: N818
    def __init__(self, message: str = "Training job not found.") -> None:
        super().__init__(message, code="TRAINING_JOB_NOT_FOUND")
