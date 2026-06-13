"""Create the bootstrap admin user if it does not already exist.

Usage (local):
    uv run python scripts/bootstrap_admin.py

Usage (Docker):
    docker compose exec api python scripts/bootstrap_admin.py

Required env vars (read from .env or environment):
    BOOTSTRAP_ADMIN_EMAIL
    BOOTSTRAP_ADMIN_PASSWORD
"""

import asyncio
import sys
from pathlib import Path

# Ensure the project root is on sys.path when run as a plain script
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select

# Import all ORM models so SQLAlchemy can resolve cross-model relationships
import src.auth.models
import src.customers.models
import src.predictions.models
import src.training.models
from src.auth.constants import Role
from src.auth.models import User
from src.auth.security import hash_password
from src.config import get_settings
from src.database import create_engine, create_session_factory


async def bootstrap() -> None:
    settings = get_settings()
    email = settings.BOOTSTRAP_ADMIN_EMAIL
    password = settings.BOOTSTRAP_ADMIN_PASSWORD

    if not email or not password:
        print("ERROR: BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD must be set.")
        sys.exit(1)

    engine = create_engine()
    factory = create_session_factory(engine)

    try:
        async with factory() as session:
            result = await session.execute(select(User).where(User.email == email))
            existing = result.scalar_one_or_none()

            if existing is not None:
                print(f"Admin user '{email}' already exists — nothing to do.")
            else:
                admin = User(
                    email=email,
                    hashed_password=hash_password(password),
                    role=Role.ADMIN,
                    is_active=True,
                )
                session.add(admin)
                await session.commit()
                print(f"Admin user '{email}' created successfully.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(bootstrap())
