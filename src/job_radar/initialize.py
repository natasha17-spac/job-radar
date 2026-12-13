import json

import yaml
from alembic.config import Config
from sqlalchemy import insert, select, update

from alembic import command
from job_radar.config import ROOT
from job_radar.database import database_url, get_engine
from job_radar.schema import companies, instruments, metadata

_COLORS = (
    "#2962FF",
    "#089981",
    "#F23645",
    "#FF9800",
    "#9C27B0",
    "#00ACC1",
)


def initialize() -> list[str]:
    alembic_config = Config(str(ROOT / "alembic.ini"))
    alembic_config.set_main_option("sqlalchemy.url", database_url().replace("%", "%%"))
    command.upgrade(alembic_config, "head")

    instrument_data = yaml.safe_load(
        (ROOT / "config" / "instruments.yaml").read_text(encoding="utf-8")
    )
    company_data = yaml.safe_load(
        (ROOT / "config" / "companies.yaml").read_text(encoding="utf-8")
    )
    if not isinstance(instrument_data, list) or not isinstance(company_data, dict):
        raise TypeError("Instrument or company configuration has an invalid shape")

    engine = get_engine()
    with engine.begin() as connection:
        for position, item in enumerate(instrument_data):
            ticker = item["ticker"]
            values = {
                "id": ticker,
                "ticker": ticker,
                "name": item["name"],
                "section": item["section"],
                "rules_json": json.dumps(item.get("rules", {}), ensure_ascii=False),
                "position": position,
                "visible": True,
                "color": item.get("color", _COLORS[position % len(_COLORS)]),
            }
            existing = connection.execute(
                select(instruments.c.id).where(instruments.c.id == ticker)
            ).first()
            if existing is None:
                connection.execute(insert(instruments).values(**values))
            else:
                connection.execute(
                    update(instruments)
                    .where(instruments.c.id == ticker)
                    .values(
                        **{
                            key: value
                            for key, value in values.items()
                            if key not in {"id", "color"}
                        }
                    )
                )
        configured = [item["ticker"] for item in instrument_data]
        connection.execute(
            update(instruments)
            .where(instruments.c.id.not_in(configured))
            .values(visible=False)
        )

        for name, company_type in company_data.items():
            existing = connection.execute(
                select(companies.c.name).where(companies.c.name == name)
            ).first()
            if existing is None:
                connection.execute(
                    insert(companies).values(name=name, company_type=company_type)
                )

        table_names = sorted(metadata.tables)
    return table_names
