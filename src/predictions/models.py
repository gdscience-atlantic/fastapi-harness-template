from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database import Base
from src.models import TimestampMixin

if TYPE_CHECKING:
    from src.auth.models import User
    from src.training.models import MlModel


class PredictionBatch(TimestampMixin, Base):
    __tablename__ = "prediction_batch"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="status_valid",
        ),
        CheckConstraint("total_items > 0", name="total_items_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    celery_task_id: Mapped[str | None] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(20))
    requested_by: Mapped[int] = mapped_column(
        ForeignKey("user.id", ondelete="RESTRICT"),
        index=True,
    )
    model_id: Mapped[int | None] = mapped_column(
        ForeignKey("ml_model.id", ondelete="RESTRICT"),
        index=True,
    )
    total_items: Mapped[int]
    error_message: Mapped[str | None] = mapped_column(String(1024))

    user: Mapped[User] = relationship(back_populates="prediction_batches", lazy="raise")
    model: Mapped[MlModel | None] = relationship(back_populates="prediction_batches", lazy="raise")
    items: Mapped[list[BatchItem]] = relationship(
        back_populates="batch", lazy="raise", cascade="all, delete-orphan"
    )


class BatchItem(TimestampMixin, Base):
    __tablename__ = "batch_item"
    __table_args__ = (
        CheckConstraint("status IN ('scored', 'no_history', 'error')", name="status_valid"),
        CheckConstraint(
            "recommendation IN ('approve', 'reject') OR recommendation IS NULL",
            name="recommendation_valid",
        ),
        CheckConstraint(
            "default_probability >= 0 AND default_probability <= 1",
            name="default_probability_range",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("prediction_batch.id", ondelete="CASCADE"),
        index=True,
    )
    # No FK: customer may not have a profile (RF11 / CA10)
    customer_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(20))
    recommendation: Mapped[str | None] = mapped_column(String(10))
    default_probability: Mapped[Decimal | None] = mapped_column(Numeric(6, 5))
    shap_contributions: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    predicted_at: Mapped[datetime | None]

    batch: Mapped[PredictionBatch] = relationship(back_populates="items", lazy="raise")
