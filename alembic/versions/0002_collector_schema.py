"""Move collection tracking into the canonical SQLAlchemy schema."""

import sqlalchemy as sa

from alembic import op

revision = "0002_collector_schema"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def _columns(table_name: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if table_name not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(table_name)}


def _add_column(table_name: str, column: sa.Column) -> None:
    if column.name not in _columns(table_name):
        op.add_column(table_name, column)


def upgrade() -> None:
    _add_column(
        "offers", sa.Column("ad_language", sa.String(), server_default="unknown")
    )
    _add_column("offers", sa.Column("description_hash", sa.String(), nullable=True))
    _add_column("offers", sa.Column("missed_runs", sa.Integer(), server_default="0"))
    _add_column("offers", sa.Column("first_missed_at", sa.Date(), nullable=True))
    _add_column("skills", sa.Column("level", sa.String(), nullable=True))
    _add_column("runs", sa.Column("trigger", sa.String(), server_default="local"))
    _add_column(
        "settings",
        sa.Column("value_json", sa.Text(), server_default="{}", nullable=False),
    )

    offer_columns = _columns("offers")
    if "language_of_ad" in offer_columns and "ad_language" in offer_columns:
        op.execute(
            "UPDATE offers SET ad_language = language_of_ad "
            "WHERE (ad_language IS NULL OR ad_language = 'unknown') "
            "AND language_of_ad IS NOT NULL"
        )

    tables = set(sa.inspect(op.get_bind()).get_table_names())
    for obsolete in ("offer_groups", "snapshots", "run_offers"):
        if obsolete in tables:
            op.drop_table(obsolete)


def downgrade() -> None:
    raise NotImplementedError("The collection schema migration is irreversible")
