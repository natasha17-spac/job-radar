import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import insert, select, update

from job_radar.database import get_engine
from job_radar.schema import offers, runs, saved_views

ROOT = Path(__file__).resolve().parents[3]
WEB_DIR = Path(__file__).resolve().parent

app = FastAPI(title="job-radar")
app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")
templates = Jinja2Templates(directory=WEB_DIR / "templates")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    with get_engine().connect() as connection:
        offer_rows = (
            connection.execute(
                select(
                    offers.c.id,
                    offers.c.title,
                    offers.c.company,
                    offers.c.url,
                    offers.c.seniority,
                    offers.c.work_mode,
                    offers.c.first_seen,
                )
                .where(offers.c.closed_at.is_(None))
                .order_by(offers.c.first_seen.desc())
                .limit(100)
            )
            .mappings()
            .all()
        )
        run_rows = (
            connection.execute(
                select(
                    runs.c.source,
                    runs.c.started_at,
                    runs.c.offers_count,
                    runs.c.status,
                    runs.c.error,
                )
                .order_by(runs.c.id.desc())
                .limit(10)
            )
            .mappings()
            .all()
        )
        view_rows = (
            connection.execute(
                select(
                    saved_views.c.id,
                    saved_views.c.name,
                    saved_views.c.filters_json,
                    saved_views.c.is_default,
                ).order_by(saved_views.c.name)
            )
            .mappings()
            .all()
        )
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "offers": offer_rows,
            "runs": run_rows,
            "views": view_rows,
            "settings": {"days": 7},
        },
    )


@app.get("/settings", response_class=HTMLResponse)
def settings(request: Request) -> HTMLResponse:
    with get_engine().connect() as connection:
        views = (
            connection.execute(
                select(
                    saved_views.c.id,
                    saved_views.c.name,
                    saved_views.c.filters_json,
                    saved_views.c.is_default,
                ).order_by(saved_views.c.name)
            )
            .mappings()
            .all()
        )
    return templates.TemplateResponse(
        request,
        "settings.html",
        {"views": views},
    )


@app.post("/api/views")
def create_view(payload: dict) -> dict:
    name = str(payload.get("name", "")).strip()
    if not name:
        return {"error": "Name is required"}
    filters = json.dumps(payload.get("filters", {}), ensure_ascii=False)
    now = datetime.now(timezone.utc)
    with get_engine().begin() as connection:
        existing = connection.execute(
            select(saved_views.c.id).where(saved_views.c.name == name)
        ).first()
        if existing:
            connection.execute(
                update(saved_views)
                .where(saved_views.c.name == name)
                .values(filters_json=filters, updated_at=now)
            )
        else:
            connection.execute(
                insert(saved_views).values(
                    name=name,
                    filters_json=filters,
                    is_default=False,
                    created_at=now,
                    updated_at=now,
                )
            )
    return {"ok": True}
