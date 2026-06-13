from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

import sqlalchemy as sa
from sqlalchemy import CheckConstraint, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database import Base
from src.models import TimestampMixin

if TYPE_CHECKING:
    from src.auth.models import User
    from src.predictions.models import PredictionBatch


class MlModel(TimestampMixin, Base):
    __tablename__ = "ml_model"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'archived')", name="status_valid"),
        Index(
            "uq_ml_model_one_active",
            "status",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[str] = mapped_column(String(40), unique=True)
    artifact_path: Mapped[str] = mapped_column(String(512))
    status: Mapped[str] = mapped_column(String(20))
    metrics: Mapped[Any | None] = mapped_column(JSONB)
    feature_schema: Mapped[dict[str, Any]] = mapped_column(JSONB)
    trained_at: Mapped[datetime] = mapped_column(server_default=sa.func.now())
    training_job_id: Mapped[int | None] = mapped_column(
        ForeignKey("training_job.id", ondelete="SET NULL"),
        index=True,
    )

    training_job: Mapped[TrainingJob | None] = relationship(
        back_populates="ml_models", lazy="raise"
    )
    prediction_batches: Mapped[list[PredictionBatch]] = relationship(
        back_populates="model", lazy="raise"
    )


class TrainingJob(TimestampMixin, Base):
    __tablename__ = "training_job"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="status_valid",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    celery_task_id: Mapped[str | None] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(20))
    requested_by: Mapped[int] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT"),
        index=True,
    )
    error_message: Mapped[str | None] = mapped_column(String(1024))
    rows_used: Mapped[int | None]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]

    user: Mapped[User] = relationship(back_populates="training_jobs", lazy="raise")
    ml_models: Mapped[list[MlModel]] = relationship(back_populates="training_job", lazy="raise")
