"""Rebuild legacy collector tables with canonical keys and columns."""

import sqlalchemy as sa

from alembic import op

revision = "0003_rebuild_collector_tables"
down_revision = "0002_collector_schema"
branch_labels = None
depends_on = None


def _columns(table_name: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    return {column["name"] for column in inspector.get_columns(table_name)}


def _rebuild(
    name: str,
    columns: list[sa.Column],
    selected_columns: list[str],
    group_by: list[str] | None = None,
) -> None:
    temporary = f"{name}_canonical"
    op.create_table(temporary, *columns)
    selected = ", ".join(selected_columns)
    query = f"SELECT DISTINCT {selected} FROM {name}"
    if group_by:
        aggregates = [
            f"MIN({column}) AS {column}"
            for column in selected_columns
            if column not in group_by
        ]
        query = (
            f"SELECT {', '.join(group_by + aggregates)} FROM {name} "
            f"GROUP BY {', '.join(group_by)}"
        )
    op.execute(f"INSERT INTO {temporary} ({selected}) {query}")
    op.drop_table(name)
    op.rename_table(temporary, name)


def upgrade() -> None:
    if "id" not in _columns("salaries"):
        _rebuild(
            "offer_locations",
            [
                sa.Column(
                    "offer_id",
                    sa.String(),
                    sa.ForeignKey("offers.id", ondelete="CASCADE"),
                    primary_key=True,
                ),
                sa.Column("city", sa.String(), primary_key=True),
                sa.Column(
                    "country", sa.String(), nullable=False, server_default="unknown"
                ),
                sa.Column(
                    "is_poland", sa.Boolean(), nullable=False, server_default="false"
                ),
            ],
            ["offer_id", "city", "country", "is_poland"],
        )
        _rebuild(
            "salaries",
            [
                sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
                sa.Column(
                    "offer_id",
                    sa.String(),
                    sa.ForeignKey("offers.id", ondelete="CASCADE"),
                    nullable=False,
                ),
                sa.Column(
                    "contract", sa.String(), nullable=False, server_default="unknown"
                ),
                sa.Column("min_raw", sa.Float()),
                sa.Column("max_raw", sa.Float()),
                sa.Column("currency", sa.String(), nullable=False),
                sa.Column("period", sa.String(), nullable=False),
                sa.Column(
                    "gross_net", sa.String(), nullable=False, server_default="unknown"
                ),
                sa.Column("min_pln_month", sa.Float()),
                sa.Column("max_pln_month", sa.Float()),
                sa.Column("min_pln_hour", sa.Float()),
                sa.Column("max_pln_hour", sa.Float()),
            ],
            [
                "offer_id",
                "contract",
                "min_raw",
                "max_raw",
                "currency",
                "period",
                "gross_net",
                "min_pln_month",
                "max_pln_month",
                "min_pln_hour",
                "max_pln_hour",
            ],
        )
        _rebuild(
            "skills",
            [
                sa.Column(
                    "offer_id",
                    sa.String(),
                    sa.ForeignKey("offers.id", ondelete="CASCADE"),
                    primary_key=True,
                ),
                sa.Column("skill", sa.String(), primary_key=True),
                sa.Column("kind", sa.String(), primary_key=True),
                sa.Column("raw_skill", sa.String(), nullable=False),
                sa.Column("level", sa.String()),
            ],
            ["offer_id", "skill", "kind", "raw_skill", "level"],
            ["offer_id", "skill", "kind"],
        )


def downgrade() -> None:
    raise NotImplementedError("The collector-table rebuild is irreversible")
