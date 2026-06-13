"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-06-12

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. user
    op.create_table(
        "user",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column(
            "is_active", sa.Boolean(), server_default="true", nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('admin', 'analyst')", name="ck_user_role_valid"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_user"),
    )
    op.create_index("ix_user_email", "user", ["email"], unique=True)

    # 2. customer_profile
    op.create_table(
        "customer_profile",
        sa.Column("customer_id", sa.String(64), nullable=False),
        sa.Column("stratum", sa.Integer(), nullable=False),
        sa.Column("city", sa.String(120), nullable=False),
        sa.Column("contract_type", sa.String(40), nullable=False),
        sa.Column("months_as_customer", sa.Integer(), nullable=False),
        sa.Column(
            "avg_monthly_consumption_m3", sa.Numeric(12, 2), nullable=True
        ),
        sa.Column("last_3_invoices_paid", sa.Integer(), nullable=False),
        sa.Column("days_overdue_last_invoice", sa.Integer(), nullable=False),
        sa.Column("total_debt_cop", sa.Numeric(16, 2), nullable=False),
        sa.Column("num_payment_agreements", sa.Integer(), nullable=False),
        sa.Column("had_service_cut", sa.Boolean(), nullable=False),
        sa.Column("last_contact_channel", sa.String(40), nullable=False),
        sa.Column("pqr_last_6months", sa.Integer(), nullable=False),
        sa.Column("consumption_trend", sa.String(20), nullable=False),
        sa.Column("defaulted_next_month", sa.Boolean(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "stratum >= 1 AND stratum <= 6",
            name="ck_customer_profile_stratum_range",
        ),
        sa.CheckConstraint(
            "last_3_invoices_paid >= 0 AND last_3_invoices_paid <= 3",
            name="ck_customer_profile_last_3_invoices_paid_range",
        ),
        sa.CheckConstraint(
            "months_as_customer >= 0",
            name="ck_customer_profile_months_as_customer_non_negative",
        ),
        sa.CheckConstraint(
            "avg_monthly_consumption_m3 >= 0",
            name="ck_customer_profile_avg_monthly_consumption_non_negative",
        ),
        sa.CheckConstraint(
            "pqr_last_6months >= 0",
            name="ck_customer_profile_pqr_last_6months_non_negative",
        ),
        sa.CheckConstraint(
            "num_payment_agreements >= 0",
            name="ck_customer_profile_num_payment_agreements_non_negative",
        ),
        sa.PrimaryKeyConstraint("customer_id", name="pk_customer_profile"),
    )

    # 3. training_job  (FK → user)
    op.create_table(
        "training_job",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("celery_task_id", sa.String(64), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("requested_by", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.String(1024), nullable=True),
        sa.Column("rows_used", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_training_job_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"],
            ["user.id"],
            name="fk_training_job_requested_by_user",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_training_job"),
    )
    op.create_index(
        "ix_training_job_celery_task_id", "training_job", ["celery_task_id"]
    )
    op.create_index(
        "ix_training_job_requested_by", "training_job", ["requested_by"]
    )

    # 4. ml_model  (FK → training_job, nullable)
    op.create_table(
        "ml_model",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("version", sa.String(40), nullable=False),
        sa.Column("artifact_path", sa.String(512), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("metrics", JSONB(), nullable=True),
        sa.Column("feature_schema", JSONB(), nullable=False),
        sa.Column(
            "trained_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("training_job_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('active', 'archived')", name="ck_ml_model_status_valid"
        ),
        sa.ForeignKeyConstraint(
            ["training_job_id"],
            ["training_job.id"],
            name="fk_ml_model_training_job_id_training_job",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ml_model"),
        sa.UniqueConstraint("version", name="uq_ml_model_version"),
    )
    op.create_index("ix_ml_model_training_job_id", "ml_model", ["training_job_id"])
    # Partial unique index: at most one active model at a time (RF7)
    op.create_index(
        "uq_ml_model_one_active",
        "ml_model",
        ["status"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )

    # 5. prediction_batch  (FK → user, FK → ml_model nullable)
    op.create_table(
        "prediction_batch",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("celery_task_id", sa.String(64), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("requested_by", sa.Integer(), nullable=False),
        sa.Column("model_id", sa.Integer(), nullable=True),
        sa.Column("total_items", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.String(1024), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_prediction_batch_status_valid",
        ),
        sa.CheckConstraint(
            "total_items > 0", name="ck_prediction_batch_total_items_positive"
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"],
            ["user.id"],
            name="fk_prediction_batch_requested_by_user",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["model_id"],
            ["ml_model.id"],
            name="fk_prediction_batch_model_id_ml_model",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_prediction_batch"),
    )
    op.create_index(
        "ix_prediction_batch_celery_task_id",
        "prediction_batch",
        ["celery_task_id"],
    )
    op.create_index(
        "ix_prediction_batch_requested_by", "prediction_batch", ["requested_by"]
    )
    op.create_index(
        "ix_prediction_batch_model_id", "prediction_batch", ["model_id"]
    )

    # 6. batch_item  (FK → prediction_batch)
    op.create_table(
        "batch_item",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("recommendation", sa.String(10), nullable=True),
        sa.Column(
            "default_probability", sa.Numeric(6, 5), nullable=True
        ),
        sa.Column("shap_contributions", JSONB(), nullable=True),
        sa.Column("predicted_at", sa.DateTime(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('scored', 'no_history', 'error')",
            name="ck_batch_item_status_valid",
        ),
        sa.CheckConstraint(
            "recommendation IN ('approve', 'reject') OR recommendation IS NULL",
            name="ck_batch_item_recommendation_valid",
        ),
        sa.CheckConstraint(
            "default_probability >= 0 AND default_probability <= 1",
            name="ck_batch_item_default_probability_range",
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["prediction_batch.id"],
            name="fk_batch_item_batch_id_prediction_batch",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_batch_item"),
    )
    op.create_index("ix_batch_item_batch_id", "batch_item", ["batch_id"])
    op.create_index("ix_batch_item_customer_id", "batch_item", ["customer_id"])


def downgrade() -> None:
    op.drop_table("batch_item")
    op.drop_table("prediction_batch")
    op.drop_index("uq_ml_model_one_active", table_name="ml_model")
    op.drop_table("ml_model")
    op.drop_table("training_job")
    op.drop_table("customer_profile")
    op.drop_table("user")
