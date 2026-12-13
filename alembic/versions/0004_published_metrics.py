"""Store publication dates for approximate history."""

import sqlalchemy as sa

from alembic import op

revision = "0004_published_metrics"
down_revision = "0003_rebuild_collector_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {
        column["name"] for column in sa.inspect(op.get_bind()).get_columns("offers")
    }
    if "published_at" not in columns:
        op.add_column("offers", sa.Column("published_at", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("offers", "published_at")
