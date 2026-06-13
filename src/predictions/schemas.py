from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field


class BatchCreateRequest(BaseModel):
    customer_ids: list[str]


class BatchCreateResponse(BaseModel):
    batch_id: int
    status: str
    total_items: int


class BatchStatusResponse(BaseModel):
    batch_id: int
    status: str
    total_items: int
    model_version: str | None = None
    created_at: datetime
    error_message: str | None = None


class ShapContribution(BaseModel):
    feature: str
    value: float
    direction: Literal["increases_risk", "decreases_risk"]


class BatchItemResult(BaseModel):
    customer_id: str
    status: str
    recommendation: str | None = None
    default_probability: Decimal | None = None
    top_contributions: list[ShapContribution] = Field(default_factory=list)
    predicted_at: datetime | None = None
    model_version: str | None = None


class PaginatedResults(BaseModel):
    items: list[Any]
    page: int
    per_page: int
    total: int
