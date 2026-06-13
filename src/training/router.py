from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import AdminUser
from src.database import get_db
from src.training import service as training_service
from src.training.schemas import TrainingJobCreateResponse, TrainingJobStatusResponse

router = APIRouter(prefix="/training", tags=["training"])

DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.post("/jobs", response_model=TrainingJobCreateResponse, status_code=202)
async def create_training_job(
    user: AdminUser,
    db: DbSession,
) -> TrainingJobCreateResponse:
    job = await training_service.create_training_job(db, user)
    return TrainingJobCreateResponse(job_id=job.id, status=job.status)


@router.get("/jobs/{job_id}", response_model=TrainingJobStatusResponse)
async def get_training_job(
    job_id: int,
    _: AdminUser,
    db: DbSession,
) -> TrainingJobStatusResponse:
    return await training_service.get_job_status(db, job_id)
