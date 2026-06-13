from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.dependencies import CurrentUser
from src.auth.exceptions import InvalidCredentials
from src.auth.schemas import LoginRequest, TokenResponse
from src.auth.service import authenticate_user, issue_token
from src.database import get_db

router = APIRouter(prefix="/auth", tags=["auth"])

DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: DbSession) -> TokenResponse:
    user = await authenticate_user(db, body.email, body.password)
    if user is None:
        raise InvalidCredentials()
    return issue_token(user)


@router.post("/logout", status_code=204)
async def logout(_: CurrentUser) -> None:
    # Stateless JWT — no server-side session to invalidate in v1.
    return None
