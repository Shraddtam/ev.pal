"""Initial EV Pal relational schema.

The schema is declared once in SQLAlchemy 2.0 models and materialized here,
which keeps SQLite and PostgreSQL constraints/enums consistent.
"""

from alembic import op

from app.db.models import Base

revision = "20261207_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind())
