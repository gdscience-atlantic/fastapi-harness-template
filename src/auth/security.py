from datetime import UTC, datetime, timedelta

import bcrypt
from jose import JWTError, jwt

from src.config import get_settings


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


def create_access_token(data: dict[str, object]) -> str:
    settings = get_settings()
    payload: dict[str, object] = data.copy()
    payload["exp"] = datetime.now(UTC) + timedelta(minutes=settings.JWT_EXP_MINUTES)
    token: str = jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALG)
    return token


def decode_token(token: str) -> dict[str, object]:
    settings = get_settings()
    try:
        result: dict[str, object] = jwt.decode(
            token, settings.JWT_SECRET, algorithms=[settings.JWT_ALG]
        )
        return result
    except JWTError as exc:
        raise ValueError("Invalid or expired token") from exc
