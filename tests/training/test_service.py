"""Tests for T017: training service."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from src.training.exceptions import NoDataToTrain, TrainingJobNotFound


class TestCreateTrainingJob:
    @pytest.mark.asyncio
    async def test_raises_no_data_to_train_when_no_profiles(self) -> None:
        from src.training.service import create_training_job

        count_result = MagicMock()
        count_result.scalar_one.return_value = 0
        db = AsyncMock()
        db.execute = AsyncMock(return_value=count_result)
        user = MagicMock(id=1)

        with pytest.raises(NoDataToTrain) as exc_info:
            await create_training_job(db, user)

        assert exc_info.value.status_code == 409
        assert exc_info.value.code == "NO_DATA_TO_TRAIN"

    @pytest.mark.asyncio
    async def test_happy_path_creates_job_and_enqueues_task(self) -> None:
        from src.training.service import create_training_job

        count_result = MagicMock()
        count_result.scalar_one.return_value = 5

        db = AsyncMock()
        db.execute = AsyncMock(return_value=count_result)
        db.add = MagicMock()
        db.commit = AsyncMock()

        async def _set_id(obj: object) -> None:
            obj.id = 99  # type: ignore[attr-defined]

        db.refresh = AsyncMock(side_effect=_set_id)

        task_result = MagicMock()
        task_result.id = "celery-uuid-abc"
        user = MagicMock(id=1)

        with patch("src.training.tasks.train_model") as mock_task:
            mock_task.delay.return_value = task_result
            job = await create_training_job(db, user)

        db.add.assert_called_once()
        assert db.commit.call_count == 2
        mock_task.delay.assert_called_once_with(99)
        assert job.celery_task_id == "celery-uuid-abc"

    @pytest.mark.asyncio
    async def test_does_not_enqueue_when_no_profiles(self) -> None:
        from src.training.service import create_training_job

        count_result = MagicMock()
        count_result.scalar_one.return_value = 0
        db = AsyncMock()
        db.execute = AsyncMock(return_value=count_result)
        user = MagicMock(id=1)

        with (
            patch("src.training.tasks.train_model") as mock_task,
            pytest.raises(NoDataToTrain),
        ):
            await create_training_job(db, user)

        mock_task.delay.assert_not_called()


class TestGetJobStatus:
    @pytest.mark.asyncio
    async def test_raises_not_found_when_job_missing(self) -> None:
        from src.training.service import get_job_status

        job_result = MagicMock()
        job_result.scalar_one_or_none.return_value = None
        db = AsyncMock()
        db.execute = AsyncMock(return_value=job_result)

        with pytest.raises(TrainingJobNotFound) as exc_info:
            await get_job_status(db, 999)

        assert exc_info.value.status_code == 404
        assert exc_info.value.code == "TRAINING_JOB_NOT_FOUND"

    @pytest.mark.asyncio
    async def test_pending_job_has_no_model_info(self) -> None:
        from src.training.service import get_job_status

        mock_job = MagicMock()
        mock_job.id = 1
        mock_job.status = "pending"
        mock_job.error_message = None

        job_result = MagicMock()
        job_result.scalar_one_or_none.return_value = mock_job
        db = AsyncMock()
        db.execute = AsyncMock(return_value=job_result)

        response = await get_job_status(db, 1)

        assert response.job_id == 1
        assert response.status == "pending"
        assert response.trained_model_version is None
        assert response.trained_at is None

    @pytest.mark.asyncio
    async def test_completed_job_returns_model_version_and_date(self) -> None:
        from src.training.service import get_job_status

        mock_job = MagicMock()
        mock_job.id = 1
        mock_job.status = "completed"
        mock_job.error_message = None

        mock_model = MagicMock()
        mock_model.version = "20260612_120000"
        mock_model.trained_at = datetime(2026, 6, 12, 12, 0, 0)

        job_result = MagicMock()
        job_result.scalar_one_or_none.return_value = mock_job

        model_result = MagicMock()
        model_result.scalar_one_or_none.return_value = mock_model

        db = AsyncMock()
        db.execute = AsyncMock(side_effect=[job_result, model_result])

        response = await get_job_status(db, 1)

        assert response.status == "completed"
        assert response.trained_model_version == "20260612_120000"
        assert response.trained_at == datetime(2026, 6, 12, 12, 0, 0)

    @pytest.mark.asyncio
    async def test_completed_job_with_no_model_returns_none_fields(self) -> None:
        from src.training.service import get_job_status

        mock_job = MagicMock()
        mock_job.id = 2
        mock_job.status = "completed"
        mock_job.error_message = None

        job_result = MagicMock()
        job_result.scalar_one_or_none.return_value = mock_job

        model_result = MagicMock()
        model_result.scalar_one_or_none.return_value = None

        db = AsyncMock()
        db.execute = AsyncMock(side_effect=[job_result, model_result])

        response = await get_job_status(db, 2)

        assert response.status == "completed"
        assert response.trained_model_version is None
        assert response.trained_at is None

    @pytest.mark.asyncio
    async def test_failed_job_includes_error_message(self) -> None:
        from src.training.service import get_job_status

        mock_job = MagicMock()
        mock_job.id = 3
        mock_job.status = "failed"
        mock_job.error_message = "Out of memory"

        job_result = MagicMock()
        job_result.scalar_one_or_none.return_value = mock_job
        db = AsyncMock()
        db.execute = AsyncMock(return_value=job_result)

        response = await get_job_status(db, 3)

        assert response.status == "failed"
        assert response.error_message == "Out of memory"
        assert response.trained_model_version is None
