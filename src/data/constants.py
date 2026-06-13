REQUIRED_COLUMNS: list[str] = [
    "customer_id",
    "stratum",
    "city",
    "contract_type",
    "months_as_customer",
    "avg_monthly_consumption_m3",
    "last_3_invoices_paid",
    "days_overdue_last_invoice",
    "total_debt_cop",
    "num_payment_agreements",
    "had_service_cut",
    "last_contact_channel",
    "pqr_last_6months",
    "consumption_trend",
    "defaulted_next_month",
]

# Per-column integer range rules: (min, max); None = unbounded.
# days_overdue_last_invoice and total_debt_cop intentionally omitted — plan §12.
COLUMN_INT_RANGES: dict[str, tuple[int | None, int | None]] = {
    "stratum": (1, 6),
    "months_as_customer": (0, None),
    "last_3_invoices_paid": (0, 3),
    "num_payment_agreements": (0, None),
    "pqr_last_6months": (0, None),
}

# Columns whose DB type allows NULL (empty cell → None, not a validation error).
NULLABLE_COLUMNS: frozenset[str] = frozenset({"avg_monthly_consumption_m3", "defaulted_next_month"})
