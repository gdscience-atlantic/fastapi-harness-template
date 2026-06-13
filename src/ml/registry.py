from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.training.models import MlModel


async def get_active_model(db: AsyncSession) -> MlModel | None:
    result = await db.execute(select(MlModel).where(MlModel.status == "active"))
    return result.scalar_one_or_none()
