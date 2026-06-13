import functools
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from anyio import to_thread
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse

from src.auth.router import router as auth_router
from src.config import get_settings
from src.data.router import router as data_router
from src.database import close_db, create_engine, init_db
from src.exceptions import AppError
from src.predictions.router import router as predictions_router
from src.training.router import router as training_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    settings = get_settings()
    init_db(create_engine())
    await to_thread.run_sync(
        functools.partial(Path(settings.MODEL_STORAGE_DIR).mkdir, parents=True, exist_ok=True)
    )
    logger.info("Application startup complete")
    try:
        yield
    finally:
        await close_db()
        logger.info("Application shutdown complete")


app = FastAPI(
    title="Credit Risk Prediction API",
    version="1.0.0",
    lifespan=lifespan,
)


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": exc.code, "message": exc.message},
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth_router)
api_router.include_router(data_router)
api_router.include_router(training_router)
api_router.include_router(predictions_router)

app.include_router(api_router)
