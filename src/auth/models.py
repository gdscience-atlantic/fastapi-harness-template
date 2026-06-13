from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.database import Base
from src.models import TimestampMixin

if TYPE_CHECKING:
    from src.predictions.models import PredictionBatch
    from src.training.models import TrainingJob


class User(TimestampMixin, Base):
    __tablename__ = "user"
    __table_args__ = (CheckConstraint("role IN ('admin', 'analyst')", name="role_valid"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(server_default="true")

    training_jobs: Mapped[list[TrainingJob]] = relationship(back_populates="user", lazy="raise")
    prediction_batches: Mapped[list[PredictionBatch]] = relationship(
        back_populates="user", lazy="raise"
    )
