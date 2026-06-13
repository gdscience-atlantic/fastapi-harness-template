from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class CustomerProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    customer_id: str
    stratum: int
    city: str
    contract_type: str
    months_as_customer: int
    avg_monthly_consumption_m3: Decimal | None
    last_3_invoices_paid: int
    days_overdue_last_invoice: int
    total_debt_cop: Decimal
    num_payment_agreements: int
    had_service_cut: bool
    last_contact_channel: str
    pqr_last_6months: int
    consumption_trend: str
    defaulted_next_month: bool | None


class CustomerFeatures(BaseModel):
    """Internal DTO — the 13 features passed to the ML pipeline."""

    stratum: int
    city: str
    contract_type: str
    months_as_customer: int
    avg_monthly_consumption_m3: Decimal | None
    last_3_invoices_paid: int
    days_overdue_last_invoice: int
    total_debt_cop: Decimal
    num_payment_agreements: int
    had_service_cut: bool
    last_contact_channel: str
    pqr_last_6months: int
    consumption_trend: str
