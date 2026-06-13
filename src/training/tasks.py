import asyncio
import datetime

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
from src.ml import trainer as ml_trainer
from src.ml.registry import get_active_model
from src.training.constants import JobStatus
from src.training.models import TrainingJob


def _profiles_to_df(profiles: list[CustomerProfile]) -> pd.DataFrame:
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
                "defaulted_next_month": int(bool(p.defaulted_next_month)),
            }
        )
    return pd.DataFrame(rows, columns=[*FEATURE_COLUMNS, "defaulted_next_month"])


async def _async_train_model(job_id: int) -> None:
    engine = create_async_engine(get_settings().DATABASE_URL)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            result = await db.execute(select(TrainingJob).where(TrainingJob.id == job_id))
            job = result.scalar_one_or_none()
            if job is None:
                return

            job.status = JobStatus.PROCESSING
            job.started_at = datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
            await db.commit()

            try:
                profiles_result = await db.execute(
                    select(CustomerProfile).where(CustomerProfile.defaulted_next_month.is_not(None))
                )
                profiles: list[CustomerProfile] = list(profiles_result.scalars().all())
                rows_df = _profiles_to_df(profiles)

                # trainer.train() commits the session internally.
                await ml_trainer.train(db, rows_df)

                # After train() commits, link the active model to this job.
                active = await get_active_model(db)
                if active is not None:
                    active.training_job_id = job.id

                job.status = JobStatus.COMPLETED
                job.rows_used = len(profiles)
                job.finished_at = datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
                await db.commit()

            except Exception as exc:
                job.status = JobStatus.FAILED
                job.error_message = str(exc)[:1024]
                job.finished_at = datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
                await db.commit()
                raise

    finally:
        await engine.dispose()


@celery_app.task(name="training.train_model")  # type: ignore[untyped-decorator]
def train_model(job_id: int) -> None:
    asyncio.run(_async_train_model(job_id))
