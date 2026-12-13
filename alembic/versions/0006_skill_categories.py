"""Store source skill categories separately from required/nice-to-have status."""

import sqlalchemy as sa

from alembic import op

revision = "0006_skill_categories"
down_revision = "0005_intraday_metrics"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {
        column["name"] for column in sa.inspect(op.get_bind()).get_columns("skills")
    }
    if "category" not in columns:
        op.add_column(
            "skills",
            sa.Column(
                "category",
                sa.String(),
                nullable=False,
                server_default="technical",
            ),
        )


def downgrade() -> None:
    columns = {
        column["name"] for column in sa.inspect(op.get_bind()).get_columns("skills")
    }
    if "category" in columns:
        op.drop_column("skills", "category")
