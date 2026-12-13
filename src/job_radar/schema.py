from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
)

metadata = MetaData()

offers = Table(
    "offers",
    metadata,
    Column("id", String, primary_key=True),
    Column("source", String, nullable=False),
    Column("url", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("company", Text, nullable=False),
    Column("company_type", String, nullable=False, server_default="unknown"),
    Column("seniority", String, nullable=False, server_default="unknown"),
    Column("work_mode", String, nullable=False, server_default="unknown"),
    Column("ad_language", String, nullable=False, server_default="unknown"),
    Column("category", String, nullable=False, server_default="unknown"),
    Column("description_hash", String),
    Column("published_at", Date),
    Column("first_seen", Date, nullable=False),
    Column("last_seen", Date, nullable=False),
    Column("closed_at", Date),
    Column("missed_runs", Integer, nullable=False, server_default="0"),
    Column("first_missed_at", Date),
    Column("dedupe_key", Text, nullable=False),
)
Index("offers_last_seen_idx", offers.c.last_seen)
Index("offers_closed_at_idx", offers.c.closed_at)

offer_locations = Table(
    "offer_locations",
    metadata,
    Column("offer_id", ForeignKey("offers.id", ondelete="CASCADE"), primary_key=True),
    Column("city", String, primary_key=True),
    Column("country", String, nullable=False, server_default="unknown"),
    Column("is_poland", Boolean, nullable=False, server_default="false"),
)

salaries = Table(
    "salaries",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("offer_id", ForeignKey("offers.id", ondelete="CASCADE"), nullable=False),
    Column("contract", String, nullable=False, server_default="unknown"),
    Column("min_raw", Float),
    Column("max_raw", Float),
    Column("currency", String, nullable=False),
    Column("period", String, nullable=False),
    Column("gross_net", String, nullable=False, server_default="unknown"),
    Column("min_pln_month", Float),
    Column("max_pln_month", Float),
    Column("min_pln_hour", Float),
    Column("max_pln_hour", Float),
)

skills = Table(
    "skills",
    metadata,
    Column("offer_id", ForeignKey("offers.id", ondelete="CASCADE"), primary_key=True),
    Column("skill", String, primary_key=True),
    Column("kind", String, primary_key=True),
    Column("raw_skill", String, nullable=False),
    Column("level", String),
    Column("category", String, nullable=False, server_default="technical"),
    Column("skill_type", String, nullable=False, server_default="other"),
)

offer_contracts = Table(
    "offer_contracts",
    metadata,
    Column("offer_id", ForeignKey("offers.id", ondelete="CASCADE"), primary_key=True),
    Column("contract", String, primary_key=True),
)

offer_languages = Table(
    "offer_languages",
    metadata,
    Column("offer_id", ForeignKey("offers.id", ondelete="CASCADE"), primary_key=True),
    Column("language", String, primary_key=True),
    Column("level", String, nullable=False, server_default="unknown"),
    Column("required", Boolean, nullable=False, server_default="true"),
)

instruments = Table(
    "instruments",
    metadata,
    Column("id", String, primary_key=True),
    Column("ticker", String, nullable=False, unique=True),
    Column("name", String, nullable=False),
    Column("section", String, nullable=False),
    Column("rules_json", Text, nullable=False),
    Column("position", Integer, nullable=False),
    Column("visible", Boolean, nullable=False, server_default="true"),
    Column("color", String, nullable=False),
)

offer_instruments = Table(
    "offer_instruments",
    metadata,
    Column("offer_id", ForeignKey("offers.id", ondelete="CASCADE"), primary_key=True),
    Column(
        "instrument_id",
        ForeignKey("instruments.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)
Index("offer_instruments_instrument_id_idx", offer_instruments.c.instrument_id)

daily_metrics = Table(
    "daily_metrics",
    metadata,
    Column("date", Date, primary_key=True),
    Column(
        "instrument_id",
        ForeignKey("instruments.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("metric", String, primary_key=True),
    Column("segment", String, primary_key=True),
    Column("value", Float, nullable=False),
    Column("p10", Float),
    Column("p25", Float),
    Column("p75", Float),
    Column("p90", Float),
    Column("n", Integer, nullable=False),
)
Index(
    "daily_metrics_instrument_metric_date_idx",
    daily_metrics.c.instrument_id,
    daily_metrics.c.metric,
    daily_metrics.c.date,
)

intraday_metrics = Table(
    "intraday_metrics",
    metadata,
    Column("ts", DateTime(timezone=True), primary_key=True),
    Column(
        "instrument_id",
        ForeignKey("instruments.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("metric", String, primary_key=True),
    Column("segment", String, primary_key=True),
    Column("value", Float, nullable=False),
    Column("n", Integer, nullable=False),
)
Index(
    "intraday_metrics_instrument_metric_ts_idx",
    intraday_metrics.c.instrument_id,
    intraday_metrics.c.metric,
    intraday_metrics.c.ts,
)

runs = Table(
    "runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("source", String, nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True)),
    Column("trigger", String, nullable=False, server_default="local"),
    Column("offers_count", Integer, nullable=False, server_default="0"),
    Column("status", String, nullable=False),
    Column("error", Text),
)

fx_rates = Table(
    "fx_rates",
    metadata,
    Column("date", Date, primary_key=True),
    Column("currency", String, primary_key=True),
    Column("rate_pln", Float, nullable=False),
)

events = Table(
    "events",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("date", Date, nullable=False),
    Column("instrument_id", ForeignKey("instruments.id", ondelete="CASCADE")),
    Column("kind", String, nullable=False),
    Column("text", Text, nullable=False),
    Column("payload_json", Text, nullable=False),
)

alerts = Table(
    "alerts",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "instrument_id",
        ForeignKey("instruments.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("metric", String, nullable=False),
    Column("segment", String, nullable=False),
    Column("condition", String, nullable=False),
    Column("threshold", Float, nullable=False),
    Column("window_days", Integer, nullable=False),
    Column("active", Boolean, nullable=False, server_default="true"),
    Column("last_triggered_at", DateTime(timezone=True)),
)

alert_hits = Table(
    "alert_hits",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("alert_id", ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False),
    Column("date", Date, nullable=False),
    Column("value", Float, nullable=False),
    Column("seen", Boolean, nullable=False, server_default="false"),
)

settings = Table(
    "settings",
    metadata,
    Column("key", String, primary_key=True),
    Column("value_json", Text, nullable=False, server_default="{}"),
)

companies = Table(
    "companies",
    metadata,
    Column("name", String, primary_key=True),
    Column("company_type", String, nullable=False),
)

saved_views = Table(
    "saved_views",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", String, nullable=False, unique=True),
    Column("filters_json", Text, nullable=False),
    Column("is_default", Boolean, nullable=False, server_default="false"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)
