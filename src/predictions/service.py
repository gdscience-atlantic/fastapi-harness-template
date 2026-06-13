from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.constants import Role
from src.auth.models import User
from src.ml.registry import get_active_model
from src.predictions.constants import BatchStatus, ItemStatus
from src.predictions.exceptions import (
    BatchNotFound,
    BatchNotOwned,
    BatchNotReady,
    EmptyBatch,
    NoModelAvailable,
)
from src.predictions.models import BatchItem, PredictionBatch
from src.predictions.schemas import PaginatedResults


async def create_batch(
    db: AsyncSession,
    user: User,
    customer_ids: list[str],
) -> PredictionBatch:
    active = await get_active_model(db)
    if active is None:
        raise NoModelAvailable()
    if not customer_ids:
        raise EmptyBatch()

    batch = PredictionBatch(
        status=BatchStatus.PENDING,
        requested_by=user.id,
        model_id=active.id,
        total_items=len(customer_ids),
    )
    db.add(batch)
    await db.flush()

    db.add_all(
        [
            BatchItem(
                batch_id=batch.id,
                customer_id=cid,
                status=ItemStatus.NO_HISTORY,
            )
            for cid in customer_ids
        ]
    )
    await db.commit()
    await db.refresh(batch)

    from src.predictions.tasks import score_batch

    score_batch.delay(batch.id)

    return batch


async def get_batch_status(
    db: AsyncSession,
    user: User,
    batch_id: int,
) -> PredictionBatch:
    result = await db.execute(select(PredictionBatch).where(PredictionBatch.id == batch_id))
    batch = result.scalar_one_or_none()
    if batch is None:
        raise BatchNotFound()
    if user.role == Role.ANALYST and batch.requested_by != user.id:
        raise BatchNotOwned()
    return batch


async def get_batch_results(
    db: AsyncSession,
    user: User,
    batch_id: int,
    page: int,
    per_page: int,
) -> PaginatedResults:
    batch = await get_batch_status(db, user, batch_id)
    if batch.status != BatchStatus.COMPLETED:
        raise BatchNotReady()

    offset = (page - 1) * per_page
    total = (
        await db.execute(
            select(func.count()).select_from(BatchItem).where(BatchItem.batch_id == batch_id)
        )
    ).scalar_one()

    items_result = await db.execute(
        select(BatchItem)
        .where(BatchItem.batch_id == batch_id)
        .order_by(BatchItem.batch_id, BatchItem.id)
        .offset(offset)
        .limit(per_page)
    )
    items = list(items_result.scalars().all())

    return PaginatedResults(items=items, page=page, per_page=per_page, total=total)


async def paginate_batch_items(
    db: AsyncSession,
    batch: PredictionBatch,
    page: int,
    per_page: int,
) -> PaginatedResults:
    """Paginate BatchItems for a pre-verified batch; raises BatchNotReady if not completed."""
    if batch.status != BatchStatus.COMPLETED:
        raise BatchNotReady()

    offset = (page - 1) * per_page
    total = (
        await db.execute(
            select(func.count()).select_from(BatchItem).where(BatchItem.batch_id == batch.id)
        )
    ).scalar_one()
    items_result = await db.execute(
        select(BatchItem)
        .where(BatchItem.batch_id == batch.id)
        .order_by(BatchItem.batch_id, BatchItem.id)
        .offset(offset)
        .limit(per_page)
    )
    return PaginatedResults(
        items=list(items_result.scalars().all()),
        page=page,
        per_page=per_page,
        total=total,
    )


async def list_batches(
    db: AsyncSession,
    user: User,
    page: int,
    per_page: int,
) -> PaginatedResults:
    offset = (page - 1) * per_page

    base_where = PredictionBatch.requested_by == user.id if user.role == Role.ANALYST else None

    count_query = select(func.count()).select_from(PredictionBatch)
    items_query = select(PredictionBatch).order_by(PredictionBatch.id.desc())
    if base_where is not None:
        count_query = count_query.where(base_where)
        items_query = items_query.where(base_where)

    total = (await db.execute(count_query)).scalar_one()
    items = list((await db.execute(items_query.offset(offset).limit(per_page))).scalars().all())

    return PaginatedResults(items=items, page=page, per_page=per_page, total=total)
