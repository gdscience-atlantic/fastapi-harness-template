from datetime import datetime

from pydantic import BaseModel


class RowError(BaseModel):
    row_number: int
    errors: list[str]


class UploadSummaryResponse(BaseModel):
    accepted: int
    rejected: int
    row_errors: list[RowError]


class DataStatusResponse(BaseModel):
    total_profiles: int
    last_upload_at: datetime | None
