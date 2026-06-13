import asyncio
import datetime
from decimal import Decimal

import pandas as pd
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import src.auth.models
import src.customers.models
import src.predictions.models
import src.training.models  # noqa: F401
from src.celery_app import celery_app
from src.config import get_settings
from src.customers.constants import FEATURE_COLUMNS
from src.customers.models import CustomerProfile
from src.ml import predictor as ml_predictor
from src.ml import storage as ml_storage
from src.ml.registry import get_active_model
from src.predictions.constants import BatchStatus, ItemStatus, Recommendation
from src.predictions.models import BatchItem, PredictionBatch


def _profiles_to_features_df(profiles: list[CustomerProfile]) -> pd.DataFrame:
    rows = []
    for p in profiles:
        rows.append(
            {
                "stratum": p.stratum,
                "city": p.city,
                "contract_type": p.contract_type,
                "months_as_customer": p.months_as_customer,
                "avg_monthly_consumption_m3": (
                    float(p.avg_monthly_consumption_m3)
                    if p.avg_monthly_consumption_m3 is not None
                    else None
                ),
                "last_3_invoices_paid": p.last_3_invoices_paid,
                "days_overdue_last_invoice": p.days_overdue_last_invoice,
                "total_debt_cop": float(p.total_debt_cop),
                "num_payment_agreements": p.num_payment_agreements,
                "had_service_cut": p.had_service_cut,
                "last_contact_channel": p.last_contact_channel,
                "pqr_last_6months": p.pqr_last_6months,
                "consumption_trend": p.consumption_trend,
            }
        )
    return pd.DataFrame(rows, columns=FEATURE_COLUMNS)


def _top_shap(shap_row: list[dict[str, object]], n: int = 5) -> list[dict[str, object]]:
    """Return top-N SHAP contributions by |value|, with direction mapped to schema values."""
    sorted_contribs = sorted(
        shap_row,
        key=lambda c: abs(float(c["value"])),  # type: ignore[arg-type]
        reverse=True,
    )
    result = []
    for c in sorted_contribs[:n]:
        direction = "increases_risk" if c["direction"] == "increases" else "decreases_risk"
        result.append({"feature": c["feature"], "value": c["value"], "direction": direction})
    return result


async def _async_score_batch(batch_id: int) -> None:
    engine = create_async_engine(get_settings().DATABASE_URL)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            batch_result = await db.execute(
                select(PredictionBatch).where(PredictionBatch.id == batch_id)
            )
            batch = batch_result.scalar_one_or_none()
            if batch is None:
                return

            batch.status = BatchStatus.PROCESSING
            await db.commit()

            try:
                active = await get_active_model(db)
                if active is None:
                    raise RuntimeError("No active model found")
                model = ml_storage.load_artifact(active.artifact_path)

                # Load all items to extract customer_ids
                items_result = await db.execute(
                    select(BatchItem).where(BatchItem.batch_id == batch_id)
                )
                items: list[BatchItem] = list(items_result.scalars().all())
                customer_ids = [item.customer_id for item in items]

                # Single bulk lookup — one SELECT WHERE customer_id IN (...)
                profiles_result = await db.execute(
                    select(CustomerProfile).where(CustomerProfile.customer_id.in_(customer_ids))
                )
                profile_map: dict[str, CustomerProfile] = {
                    p.customer_id: p for p in profiles_result.scalars().all()
                }

                # Vectorized predict + SHAP on all profiles at once
                has_profile = [cid for cid in customer_ids if cid in profile_map]
                scored: dict[str, tuple[float, list[dict[str, object]]]] = {}
                if has_profile:
                    profile_list = [profile_map[cid] for cid in has_profile]
                    df = _profiles_to_features_df(profile_list)
                    probas, _ = ml_predictor.predict_batch(model, df)
                    shap_rows = ml_predictor.compute_shap(model, df)
                    for i, cid in enumerate(has_profile):
                        scored[cid] = (float(probas[i]), shap_rows[i])

                now = datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
                for item in items:
                    cid = item.customer_id
                    if cid not in profile_map:
                        item.status = ItemStatus.NO_HISTORY
                        item.recommendation = None
                        item.default_probability = None
                        item.shap_contributions = None
                        item.predicted_at = None
                    else:
                        proba, shap_row = scored[cid]
                        item.status = ItemStatus.SCORED
                        item.default_probability = Decimal(str(round(proba, 5)))
                        item.recommendation = (
                            Recommendation.APPROVE if proba < 0.5 else Recommendation.REJECT
                        )
                        item.shap_contributions = _top_shap(shap_row)
                        item.predicted_at = now

                batch.status = BatchStatus.COMPLETED
                batch.model_id = active.id
                await db.commit()

            except Exception as exc:
                batch.status = BatchStatus.FAILED
                batch.error_message = str(exc)[:1024]
                await db.commit()
                raise

    finally:
        await engine.dispose()


@celery_app.task(name="predictions.score_batch")  # type: ignore[untyped-decorator]
def score_batch(batch_id: int) -> None:
    asyncio.run(_async_score_batch(batch_id))
