FEATURE_COLUMNS: list[str] = [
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
]

# Columns that go through OrdinalEncoder in the ML pipeline (T015).
CATEGORICAL_COLUMNS: list[str] = [
    "city",
    "contract_type",
    "last_contact_channel",
    "consumption_trend",
]

# Sentinel written to `consumption_trend` when the raw CSV value is blank (T012).
CONSUMPTION_TREND_UNKNOWN = "unknown"
