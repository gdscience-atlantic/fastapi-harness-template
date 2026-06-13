from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.models import User
from src.customers.models import CustomerProfile
from src.training.constants import JobStatus
from src.training.exceptions import NoDataToTrain, TrainingJobNotFound
from src.training.models import MlModel, TrainingJob
from src.training.schemas import TrainingJobStatusResponse


async def create_training_job(db: AsyncSession, user: User) -> TrainingJob:
    count = (await db.execute(select(func.count()).select_from(CustomerProfile))).scalar_one()
    if count == 0:
        raise NoDataToTrain()

    job = TrainingJob(status=JobStatus.PENDING, requested_by=user.id)
    db.add(job)
    await db.commit()
    await db.refresh(job)

    # Import here to avoid circular imports at module level (tasks → service).
    from src.training.tasks import train_model

    async_result = train_model.delay(job.id)
    job.celery_task_id = async_result.id
    await db.commit()

    return job


async def get_job_status(db: AsyncSession, job_id: int) -> TrainingJobStatusResponse:
    result = await db.execute(select(TrainingJob).where(TrainingJob.id == job_id))
    job = result.scalar_one_or_none()
    if job is None:
        raise TrainingJobNotFound()

    version = None
    trained_at = None
    if job.status == JobStatus.COMPLETED:
        model_result = await db.execute(select(MlModel).where(MlModel.training_job_id == job.id))
        model = model_result.scalar_one_or_none()
        if model is not None:
            version = model.version
            trained_at = model.trained_at

    return TrainingJobStatusResponse(
        job_id=job.id,
        status=job.status,
        trained_model_version=version,
        trained_at=trained_at,
        error_message=job.error_message,
    )
