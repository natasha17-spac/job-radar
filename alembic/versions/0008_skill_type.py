"""Store the catalog type of each skill."""

import sqlalchemy as sa

from alembic import op

revision = "0008_skill_type"
down_revision = "0007_offer_category"
branch_labels = None
depends_on = None


def upgrade() -> None:
    columns = {
        column["name"] for column in sa.inspect(op.get_bind()).get_columns("skills")
    }
    if "skill_type" not in columns:
        op.add_column(
            "skills",
            sa.Column(
                "skill_type",
                sa.String(),
                nullable=False,
                server_default="other",
            ),
        )


def downgrade() -> None:
    columns = {
        column["name"] for column in sa.inspect(op.get_bind()).get_columns("skills")
    }
    if "skill_type" in columns:
        op.drop_column("skills", "skill_type")
