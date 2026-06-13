from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import AdminUser
from src.data import service as data_service
from src.data.schemas import DataStatusResponse, UploadSummaryResponse
from src.database import get_db

router = APIRouter(prefix="/data", tags=["data"])

DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.post("/uploads", response_model=UploadSummaryResponse)
async def upload_csv(
    file: UploadFile,
    _: AdminUser,
    db: DbSession,
) -> UploadSummaryResponse:
    file_bytes = await file.read()
    return await data_service.process_upload(db, file_bytes, file.filename or "upload.csv")


@router.get("/status", response_model=DataStatusResponse)
async def get_status(
    _: AdminUser,
    db: DbSession,
) -> DataStatusResponse:
    return await data_service.get_data_status(db)
