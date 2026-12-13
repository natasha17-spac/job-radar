"""Store the source category of each offer."""

import sqlalchemy as sa

from alembic import op

revision = "0007_offer_category"
down_revision = "0006_skill_categories"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {
        column["name"] for column in sa.inspect(op.get_bind()).get_columns("offers")
    }
    if "category" not in columns:
        op.add_column(
            "offers",
            sa.Column(
                "category",
                sa.String(),
                nullable=False,
                server_default="unknown",
            ),
        )


def downgrade() -> None:
    columns = {
        column["name"] for column in sa.inspect(op.get_bind()).get_columns("offers")
    }
    if "category" in columns:
        op.drop_column("offers", "category")
