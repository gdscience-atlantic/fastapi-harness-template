from decimal import Decimal

from sqlalchemy import CheckConstraint, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base
from src.models import TimestampMixin


class CustomerProfile(TimestampMixin, Base):
    __tablename__ = "customer_profile"
    __table_args__ = (
        CheckConstraint("stratum >= 1 AND stratum <= 6", name="stratum_range"),
        CheckConstraint(
            "last_3_invoices_paid >= 0 AND last_3_invoices_paid <= 3",
            name="last_3_invoices_paid_range",
        ),
        CheckConstraint("months_as_customer >= 0", name="months_as_customer_non_negative"),
        CheckConstraint(
            "avg_monthly_consumption_m3 >= 0",
            name="avg_monthly_consumption_non_negative",
        ),
        CheckConstraint("pqr_last_6months >= 0", name="pqr_last_6months_non_negative"),
        CheckConstraint(
            "num_payment_agreements >= 0",
            name="num_payment_agreements_non_negative",
        ),
        # days_overdue_last_invoice and total_debt_cop intentionally have no >= 0
        # constraint: negative values are valid business data (advance payments /
        # credit balances — plan §12).
    )

    customer_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    stratum: Mapped[int]
    city: Mapped[str] = mapped_column(String(120))
    contract_type: Mapped[str] = mapped_column(String(40))
    months_as_customer: Mapped[int]
    avg_monthly_consumption_m3: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    last_3_invoices_paid: Mapped[int]
    days_overdue_last_invoice: Mapped[int]
    total_debt_cop: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    num_payment_agreements: Mapped[int]
    had_service_cut: Mapped[bool]
    last_contact_channel: Mapped[str] = mapped_column(String(40))
    pqr_last_6months: Mapped[int]
    consumption_trend: Mapped[str] = mapped_column(String(20))
    defaulted_next_month: Mapped[bool | None]
