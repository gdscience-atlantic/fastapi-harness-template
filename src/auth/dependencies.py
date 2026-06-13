from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.constants import Role
from src.auth.exceptions import InsufficientRole, NotAuthenticated
from src.auth.models import User
from src.auth.security import decode_token
from src.database import get_db

_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    if credentials is None:
        raise NotAuthenticated()
    try:
        payload = decode_token(credentials.credentials)
        user_id = int(str(payload["sub"]))
    except Exception as exc:
        raise NotAuthenticated() from exc

    result = await db.execute(select(User).where(User.id == user_id, User.is_active.is_(True)))
    user = result.scalar_one_or_none()
    if user is None:
        raise NotAuthenticated()
    return user


async def require_admin(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    if user.role != Role.ADMIN:
        raise InsufficientRole()
    return user


async def require_analyst_or_admin(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    if user.role not in (Role.ADMIN, Role.ANALYST):
        raise InsufficientRole()
    return user


# Annotated aliases for use in router signatures
CurrentUser = Annotated[User, Depends(get_current_user)]
AdminUser = Annotated[User, Depends(require_admin)]
AnalystOrAdminUser = Annotated[User, Depends(require_analyst_or_admin)]
