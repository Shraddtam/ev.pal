"""Add owner_vehicles, vehicle_issues, attachments, and dispatch tables."""

from alembic import op

from app.db.models import Base

revision = "20261208_0002"
down_revision = "20261207_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    for table in ("vehicle_issue_dispatches", "vehicle_issue_attachments", "vehicle_issues", "owner_vehicles"):
        op.drop_table(table)
