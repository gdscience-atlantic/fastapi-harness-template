from datetime import datetime

from pydantic import BaseModel


class TrainingJobCreateResponse(BaseModel):
    job_id: int
    status: str


class TrainingJobStatusResponse(BaseModel):
    job_id: int
    status: str
    trained_model_version: str | None = None
    trained_at: datetime | None = None
    error_message: str | None = None
