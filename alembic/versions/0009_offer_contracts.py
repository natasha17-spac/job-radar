"""Store contract types offered by each vacancy, with or without salary."""

import sqlalchemy as sa

from alembic import op

revision = "0009_offer_contracts"
down_revision = "0008_skill_type"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "offer_contracts" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "offer_contracts",
        sa.Column(
            "offer_id",
            sa.String(),
            sa.ForeignKey("offers.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("contract", sa.String(), primary_key=True),
    )
    op.execute(
        "INSERT INTO offer_contracts (offer_id, contract) "
        "SELECT DISTINCT offer_id, contract FROM salaries WHERE contract != 'unknown'"
    )


def downgrade() -> None:
    if "offer_contracts" in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table("offer_contracts")
