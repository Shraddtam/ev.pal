"""Upgrade users table, add user_sessions, security_events, vehicle_maintenance_logs, and composite indexes.

Revision ID: 20261208_0003
Revises: 20261208_0002
Create Date: 2026-12-08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261208_0003"
down_revision = "20261208_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Upgrade `users` table with full identity, credential, role & lockout columns
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("email", sa.String(length=255), nullable=True))
        batch.add_column(sa.Column("full_name", sa.String(length=160), nullable=False, server_default="EV Pal User"))
        batch.add_column(sa.Column("phone", sa.String(length=40), nullable=True))
        batch.add_column(sa.Column("city", sa.String(length=100), nullable=True))
        batch.add_column(sa.Column("password_hash", sa.String(length=512), nullable=True))
        batch.add_column(sa.Column("role", sa.String(length=20), nullable=False, server_default="user"))
        batch.add_column(sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))
        batch.add_column(sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("failed_login_attempts", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_index("ix_users_email", ["email"], unique=True)
        batch.create_index("ix_users_role", ["role"], unique=False)
        batch.create_index("ix_users_is_active", ["is_active"], unique=False)

    # 2. Create `user_sessions` table
    op.create_table(
        "user_sessions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("refresh_token_hash", sa.String(length=128), nullable=False),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])
    op.create_index("ix_user_sessions_refresh_token_hash", "user_sessions", ["refresh_token_hash"], unique=True)
    op.create_index("ix_user_sessions_expires_at", "user_sessions", ["expires_at"])
    op.create_index("ix_user_sessions_revoked_at", "user_sessions", ["revoked_at"])
    op.create_index("ix_user_sessions_user_active", "user_sessions", ["user_id", "revoked_at", "expires_at"])

    # 3. Create `security_events` table
    op.create_table(
        "security_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("details_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_security_events_user_id", "security_events", ["user_id"])
    op.create_index("ix_security_events_event_type", "security_events", ["event_type"])
    op.create_index("ix_security_events_ip_address", "security_events", ["ip_address"])
    op.create_index("ix_security_events_request_id", "security_events", ["request_id"])
    op.create_index("ix_security_events_created_at", "security_events", ["created_at"])
    op.create_index("ix_security_events_user_type", "security_events", ["user_id", "event_type", "created_at"])

    # 4. Create `vehicle_maintenance_logs` table
    op.create_table(
        "vehicle_maintenance_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vehicle_id", sa.Integer(), sa.ForeignKey("owner_vehicles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("service_date", sa.Date(), nullable=False),
        sa.Column("odometer_km", sa.Float(), nullable=True),
        sa.Column("service_type", sa.String(length=120), nullable=False),
        sa.Column("provider_name", sa.String(length=200), nullable=True),
        sa.Column("cost_inr", sa.Float(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("next_due_date", sa.Date(), nullable=True),
        sa.Column("next_due_km", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("cost_inr IS NULL OR cost_inr >= 0", name="ck_maintenance_cost_nonneg"),
        sa.CheckConstraint("odometer_km IS NULL OR odometer_km >= 0", name="ck_maintenance_odometer_nonneg"),
    )
    op.create_index("ix_vehicle_maintenance_logs_vehicle_id", "vehicle_maintenance_logs", ["vehicle_id"])
    op.create_index("ix_vehicle_maintenance_logs_service_date", "vehicle_maintenance_logs", ["service_date"])
    op.create_index("ix_vehicle_maintenance_logs_service_type", "vehicle_maintenance_logs", ["service_type"])

    # 5. Composite indexes on operational tables
    op.create_index("ix_owner_vehicles_user_created", "owner_vehicles", ["user_id", "created_at"])
    op.create_index("ix_vehicle_issues_vehicle_status", "vehicle_issues", ["vehicle_id", "status"])
    op.create_index("ix_saved_scenarios_user_tab", "saved_scenarios", ["user_id", "tab", "created_at"])
    op.create_index("ix_chargers_city_state", "chargers", ["city", "state"])
    op.create_index("ix_state_policies_state_vtype", "state_policies", ["state", "vehicle_type"])


def downgrade() -> None:
    op.drop_index("ix_state_policies_state_vtype", table_name="state_policies")
    op.drop_index("ix_chargers_city_state", table_name="chargers")
    op.drop_index("ix_saved_scenarios_user_tab", table_name="saved_scenarios")
    op.drop_index("ix_vehicle_issues_vehicle_status", table_name="vehicle_issues")
    op.drop_index("ix_owner_vehicles_user_created", table_name="owner_vehicles")
    op.drop_table("vehicle_maintenance_logs")
    op.drop_table("security_events")
    op.drop_table("user_sessions")
    with op.batch_alter_table("users") as batch:
        batch.drop_index("ix_users_is_active")
        batch.drop_index("ix_users_role")
        batch.drop_index("ix_users_email")
        for col in (
            "updated_at",
            "last_login_at",
            "locked_until",
            "failed_login_attempts",
            "email_verified",
            "is_active",
            "role",
            "password_hash",
            "city",
            "phone",
            "full_name",
            "email",
        ):
            batch.drop_column(col)
