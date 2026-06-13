from celery import Celery  # type: ignore[import-untyped]

from src.config import get_settings


def create_celery() -> Celery:
    settings = get_settings()
    app = Celery(
        "worker",
        include=[
            "src.training.tasks",
            "src.predictions.tasks",
        ],
    )
    app.conf.update(
        broker_url=settings.REDIS_URL,
        result_backend=settings.REDIS_URL,
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        task_soft_time_limit=300,
        task_time_limit=360,
        worker_prefetch_multiplier=1,
        task_acks_late=True,
    )
    return app


celery_app = create_celery()
