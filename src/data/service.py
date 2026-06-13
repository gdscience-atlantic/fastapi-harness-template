import io
from decimal import Decimal, InvalidOperation

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.customers.constants import CONSUMPTION_TREND_UNKNOWN
from src.customers.models import CustomerProfile
from src.customers.service import upsert_profiles
from src.data.constants import COLUMN_INT_RANGES, REQUIRED_COLUMNS
from src.data.exceptions import EmptyFile, InvalidFile, MissingColumns
from src.data.schemas import DataStatusResponse, RowError, UploadSummaryResponse


def _parse_bool(val: str) -> bool | None:
    s = val.strip().lower()
    if s in ("1", "true"):
        return True
    if s in ("0", "false"):
        return False
    try:
        f = float(s)
        if f in (0.0, 1.0):
            return bool(int(f))
    except ValueError:
        pass
    return None


def _validate_row(row: pd.Series, row_num: int) -> tuple[dict | None, RowError | None]:  # type: ignore[type-arg]
    errors: list[str] = []
    record: dict = {}  # type: ignore[type-arg]

    # customer_id
    raw_cid = row["customer_id"]
    if pd.isna(raw_cid):
        errors.append("customer_id: missing")
    else:
        record["customer_id"] = str(raw_cid).strip()

    # Integer columns with optional range constraints
    int_cols = [
        "stratum",
        "months_as_customer",
        "last_3_invoices_paid",
        "days_overdue_last_invoice",
        "num_payment_agreements",
        "pqr_last_6months",
    ]
    for col in int_cols:
        raw = row[col]
        if pd.isna(raw):
            errors.append(f"{col}: missing")
            continue
        try:
            val = int(float(str(raw)))
        except (ValueError, TypeError):
            errors.append(f"{col}: expected integer, got {raw!r}")
            continue
        lo, hi = COLUMN_INT_RANGES.get(col, (None, None))
        if lo is not None and val < lo:
            errors.append(f"{col}: must be >= {lo}, got {val}")
            continue
        if hi is not None and val > hi:
            errors.append(f"{col}: must be <= {hi}, got {val}")
            continue
        record[col] = val

    # city (already normalized; keep as-is)
    raw_city = row["city"]
    record["city"] = "" if pd.isna(raw_city) else str(raw_city)

    # contract_type
    raw_ct = row["contract_type"]
    record["contract_type"] = "" if pd.isna(raw_ct) else str(raw_ct).strip()

    # avg_monthly_consumption_m3 (nullable decimal, no lower bound per model — plan §12)
    raw_avg = row["avg_monthly_consumption_m3"]
    if pd.isna(raw_avg):
        record["avg_monthly_consumption_m3"] = None
    else:
        try:
            record["avg_monthly_consumption_m3"] = Decimal(str(raw_avg))
        except InvalidOperation:
            errors.append(f"avg_monthly_consumption_m3: expected decimal, got {raw_avg!r}")

    # total_debt_cop (decimal, can be negative — plan §12)
    raw_debt = row["total_debt_cop"]
    if pd.isna(raw_debt):
        errors.append("total_debt_cop: missing")
    else:
        try:
            record["total_debt_cop"] = Decimal(str(raw_debt))
        except InvalidOperation:
            errors.append(f"total_debt_cop: expected decimal, got {raw_debt!r}")

    # had_service_cut (bool)
    raw_cut = row["had_service_cut"]
    if pd.isna(raw_cut):
        errors.append("had_service_cut: missing")
    else:
        bval = _parse_bool(str(raw_cut))
        if bval is None:
            errors.append(f"had_service_cut: expected bool (0/1/true/false), got {raw_cut!r}")
        else:
            record["had_service_cut"] = bval

    # last_contact_channel
    raw_lcc = row["last_contact_channel"]
    record["last_contact_channel"] = "" if pd.isna(raw_lcc) else str(raw_lcc).strip()

    # consumption_trend (already normalized to 'unknown' if empty)
    raw_trend = row["consumption_trend"]
    record["consumption_trend"] = (
        CONSUMPTION_TREND_UNKNOWN if pd.isna(raw_trend) else str(raw_trend)
    )

    # defaulted_next_month (nullable bool)
    raw_def = row["defaulted_next_month"]
    if pd.isna(raw_def):
        record["defaulted_next_month"] = None
    else:
        dval = _parse_bool(str(raw_def))
        if dval is None:
            errors.append(f"defaulted_next_month: expected bool (0/1/true/false), got {raw_def!r}")
        else:
            record["defaulted_next_month"] = dval

    if errors:
        return None, RowError(row_number=row_num, errors=errors)
    return record, None


async def process_upload(
    db: AsyncSession, file_bytes: bytes, filename: str
) -> UploadSummaryResponse:
    # 1. Parse CSV
    try:
        df = pd.read_csv(io.BytesIO(file_bytes), dtype=str, keep_default_na=True)
    except Exception as exc:
        raise InvalidFile(f"Could not parse '{filename}' as CSV: {exc}") from exc

    # 2. Check required columns
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise MissingColumns(missing)

    # 3. Check at least one data row
    if df.empty:
        raise EmptyFile()

    # 4. Normalize before per-row validation (plan §12)
    df["city"] = df["city"].str.strip().str.lower()
    df["consumption_trend"] = df["consumption_trend"].fillna("").str.strip()
    df.loc[df["consumption_trend"] == "", "consumption_trend"] = CONSUMPTION_TREND_UNKNOWN

    # 5. Validate each row; collect valid records and errors
    valid_records: list[dict[str, object]] = []
    row_errors: list[RowError] = []

    for idx, row in df.iterrows():
        row_num = int(str(idx)) + 2  # +2: header row + 1-based
        record, error = _validate_row(row, row_num)
        if error:
            row_errors.append(error)
        elif record:
            valid_records.append(record)

    # 6. Upsert valid rows
    if valid_records:
        await upsert_profiles(db, valid_records)

    return UploadSummaryResponse(
        accepted=len(valid_records),
        rejected=len(row_errors),
        row_errors=row_errors,
    )


async def get_data_status(db: AsyncSession) -> DataStatusResponse:
    total_result = await db.execute(select(func.count()).select_from(CustomerProfile))
    total = total_result.scalar_one()

    last_result = await db.execute(select(func.max(CustomerProfile.updated_at)))
    last_at = last_result.scalar_one()

    return DataStatusResponse(total_profiles=total, last_upload_at=last_at)
