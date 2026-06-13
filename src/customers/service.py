from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.customers.models import CustomerProfile


async def upsert_profiles(db: AsyncSession, records: list[dict[str, object]]) -> int:
    """Insert or update customer profiles.

    Uses PostgreSQL INSERT ... ON CONFLICT (customer_id) DO UPDATE so that
    a single round-trip handles both new and existing customers (CA4 / RF4).
    Returns the number of rows affected.
    """
    if not records:
        return 0

    # Deduplicate by customer_id keeping the last occurrence — prevents
    # "ON CONFLICT DO UPDATE command cannot affect row a second time" when the
    # CSV contains duplicate customer_ids within the same batch.
    deduped: dict[str, dict[str, object]] = {}
    for r in records:
        deduped[str(r["customer_id"])] = r
    records = list(deduped.values())

    stmt = insert(CustomerProfile).values(records)
    update_cols = {c.name: c for c in stmt.excluded if c.name not in ("customer_id", "created_at")}
    stmt = stmt.on_conflict_do_update(
        index_elements=["customer_id"],
        set_=update_cols,
    )
    cursor = await db.execute(stmt)
    await db.commit()
    return cursor.rowcount  # type: ignore[attr-defined, no-any-return]


async def get_profiles_by_ids(db: AsyncSession, ids: list[str]) -> dict[str, CustomerProfile]:
    """Fetch multiple profiles in a single query keyed by customer_id."""
    if not ids:
        return {}
    result = await db.execute(select(CustomerProfile).where(CustomerProfile.customer_id.in_(ids)))
    return {row.customer_id: row for row in result.scalars()}
