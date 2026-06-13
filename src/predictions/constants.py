from enum import StrEnum


class BatchStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class Recommendation(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


class ItemStatus(StrEnum):
    SCORED = "scored"
    NO_HISTORY = "no_history"
    ERROR = "error"
