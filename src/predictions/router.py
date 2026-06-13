from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.predictions import service as predictions_service
from src.predictions.constants import ItemStatus
from src.predictions.dependencies import AuthedUser, ValidBatch
from src.predictions.models import PredictionBatch
from src.predictions.schemas import (
    BatchCreateRequest,
    BatchCreateResponse,
    BatchItemResult,
    BatchStatusResponse,
    PaginatedResults,
    ShapContribution,
)

router = APIRouter(prefix="/predictions", tags=["predictions"])
DbSession = Annotated[AsyncSession, Depends(get_db)]


async def _get_model_version(db: AsyncSession, model_id: int | None) -> str | None:
    if model_id is None:
        return None
    from src.training.models import MlModel

    result = await db.execute(select(MlModel.version).where(MlModel.id == model_id))
    row = result.scalar_one_or_none()
    return row


def _batch_to_response(batch: PredictionBatch, model_version: str | None) -> BatchStatusResponse:
    return BatchStatusResponse(
        batch_id=batch.id,
        status=batch.status,
        total_items=batch.total_items,
        model_version=model_version,
        created_at=batch.created_at,
        error_message=batch.error_message,
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post("/batches", response_model=BatchCreateResponse, status_code=202)
async def create_batch(
    request: BatchCreateRequest,
    user: AuthedUser,
    db: DbSession,
) -> BatchCreateResponse:
    batch = await predictions_service.create_batch(db, user, request.customer_ids)
    return BatchCreateResponse(
        batch_id=batch.id, status=batch.status, total_items=batch.total_items
    )


@router.get("/batches/{batch_id}", response_model=BatchStatusResponse)
async def get_batch_status(
    batch: ValidBatch,
    db: DbSession,
) -> BatchStatusResponse:
    model_version = await _get_model_version(db, batch.model_id)
    return _batch_to_response(batch, model_version)


@router.get("/batches/{batch_id}/results", response_model=PaginatedResults)
async def get_batch_results(
    batch: ValidBatch,
    db: DbSession,
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=50, ge=1, le=200),
) -> PaginatedResults:
    paginated = await predictions_service.paginate_batch_items(db, batch, page, per_page)
    model_version = await _get_model_version(db, batch.model_id)
    result_items = [
        BatchItemResult(
            customer_id=item.customer_id,
            status=item.status,
            recommendation=item.recommendation,
            default_probability=item.default_probability,
            top_contributions=(
                [ShapContribution(**c) for c in item.shap_contributions]
                if item.status == ItemStatus.SCORED and item.shap_contributions
                else []
            ),
            predicted_at=item.predicted_at,
            model_version=model_version if item.status == ItemStatus.SCORED else None,
        )
        for item in paginated.items
    ]
    return PaginatedResults(
        items=result_items,
        page=paginated.page,
        per_page=paginated.per_page,
        total=paginated.total,
    )


@router.get("/batches", response_model=PaginatedResults)
async def list_batches(
    user: AuthedUser,
    db: DbSession,
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=50, ge=1, le=200),
) -> PaginatedResults:
    paginated = await predictions_service.list_batches(db, user, page, per_page)
    batches: list[PredictionBatch] = paginated.items

    model_ids = {b.model_id for b in batches if b.model_id is not None}
    model_versions: dict[int, str] = {}
    if model_ids:
        from src.training.models import MlModel

        ml_result = await db.execute(
            select(MlModel.id, MlModel.version).where(MlModel.id.in_(model_ids))
        )
        model_versions = {row.id: row.version for row in ml_result.all()}

    response_items = [
        _batch_to_response(b, model_versions.get(b.model_id) if b.model_id else None)
        for b in batches
    ]
    return PaginatedResults(
        items=response_items,
        page=paginated.page,
        per_page=paginated.per_page,
        total=paginated.total,
    )
