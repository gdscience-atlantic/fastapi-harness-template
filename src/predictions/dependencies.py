from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import AdminUser, AnalystOrAdminUser  # noqa: F401 — re-exported
from src.database import get_db
from src.predictions import service as predictions_service
from src.predictions.models import PredictionBatch

DbSession = Annotated[AsyncSession, Depends(get_db)]


async def valid_batch_id(
    batch_id: int,
    user: AnalystOrAdminUser,
    db: DbSession,
) -> PredictionBatch:
    """Verify batch exists and the requesting user is authorized to access it."""
    return await predictions_service.get_batch_status(db, user, batch_id)


ValidBatch = Annotated[PredictionBatch, Depends(valid_batch_id)]
AuthedUser = AnalystOrAdminUser
