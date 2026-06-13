import datetime
from typing import Any

import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.metrics import average_precision_score, roc_auc_score  # type: ignore[import-untyped]
from sklearn.model_selection import train_test_split  # type: ignore[import-untyped]
from sklearn.pipeline import Pipeline  # type: ignore[import-untyped]
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from src.customers.constants import FEATURE_COLUMNS
from src.ml import storage
from src.ml.pipeline import build_pipeline
from src.training.models import MlModel

_TARGET_COLUMN = "defaulted_next_month"


async def train(db: AsyncSession, rows_df: pd.DataFrame) -> tuple[Any, dict[str, float]]:
    x_all = rows_df[FEATURE_COLUMNS]
    y_all = rows_df[_TARGET_COLUMN].astype(int)

    x_train, x_test, y_train, y_test = train_test_split(
        x_all, y_all, test_size=0.2, stratify=y_all, random_state=42
    )

    preprocessor = build_pipeline().named_steps["preprocessor"]
    full_pipeline = Pipeline(
        [
            ("preprocessor", preprocessor),
            ("classifier", LGBMClassifier(class_weight="balanced", random_state=42)),
        ]
    )
    full_pipeline.fit(x_train, y_train)

    y_proba = full_pipeline.predict_proba(x_test)[:, 1]
    metrics: dict[str, float] = {
        "pr_auc": float(average_precision_score(y_test, y_proba)),
        "roc_auc": float(roc_auc_score(y_test, y_proba)),
    }

    version = datetime.datetime.now(datetime.UTC).strftime("%Y%m%d_%H%M%S")
    artifact_path = storage.save_artifact(full_pipeline, version)

    await db.execute(update(MlModel).where(MlModel.status == "active").values(status="archived"))
    model_record = MlModel(
        version=version,
        artifact_path=str(artifact_path),
        status="active",
        metrics=metrics,
        feature_schema={"feature_columns": FEATURE_COLUMNS},
    )
    db.add(model_record)
    await db.commit()
    await db.refresh(model_record)

    return full_pipeline, metrics
