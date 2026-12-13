"""Store hourly market observations."""

import sqlalchemy as sa

from alembic import op

revision = "0005_intraday_metrics"
down_revision = "0004_published_metrics"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "intraday_metrics" not in inspector.get_table_names():
        op.create_table(
            "intraday_metrics",
            sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
            sa.Column("instrument_id", sa.String(), nullable=False),
            sa.Column("metric", sa.String(), nullable=False),
            sa.Column("segment", sa.String(), nullable=False),
            sa.Column("value", sa.Float(), nullable=False),
            sa.Column("n", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(
                ["instrument_id"], ["instruments.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("ts", "instrument_id", "metric", "segment"),
        )
    indexes = {
        index["name"]
        for index in sa.inspect(op.get_bind()).get_indexes("intraday_metrics")
    }
    if "intraday_metrics_instrument_metric_ts_idx" not in indexes:
        op.create_index(
            "intraday_metrics_instrument_metric_ts_idx",
            "intraday_metrics",
            ["instrument_id", "metric", "ts"],
        )


def downgrade() -> None:
    op.drop_index(
        "intraday_metrics_instrument_metric_ts_idx",
        table_name="intraday_metrics",
    )
    op.drop_table("intraday_metrics")
