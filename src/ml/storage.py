from pathlib import Path
from typing import Any

import joblib  # type: ignore[import-untyped]

from src.config import get_settings


def save_artifact(obj: Any, version: str) -> Path:
    path = Path(get_settings().MODEL_STORAGE_DIR) / f"{version}.joblib"
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(obj, path)
    return path


def load_artifact(path: str | Path) -> Any:
    return joblib.load(path)
