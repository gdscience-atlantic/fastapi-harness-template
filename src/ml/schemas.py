from datetime import datetime
from typing import Any

from pydantic import BaseModel


class ModelMetadata(BaseModel):
    version: str
    trained_at: datetime
    metrics: dict[str, Any]
    feature_schema: dict[str, Any]


class FeatureContribution(BaseModel):
    feature: str
    value: float
    direction: str  # "increases" | "decreases" risk
