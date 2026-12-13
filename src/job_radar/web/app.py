import json
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from job_radar.db import connect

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
    conn = connect()
    offers = conn.execute(
        "SELECT id, title, company, url, seniority, work_mode, first_seen "
        "FROM offers WHERE closed_at IS NULL ORDER BY first_seen DESC LIMIT 100"
    ).fetchall()
    runs = conn.execute(
        "SELECT source, started_at, offers_count, status, error "
        "FROM runs ORDER BY id DESC LIMIT 10"
    ).fetchall()
    views = conn.execute(
        "SELECT id, name, filters_json, is_default FROM saved_views ORDER BY name"
    ).fetchall()
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "offers": offers,
            "runs": runs,
            "views": views,
            "settings": {"days": 7},
        },
    )


@app.get("/settings", response_class=HTMLResponse)
def settings(request: Request) -> HTMLResponse:
    conn = connect()
    views = conn.execute(
        "SELECT id, name, filters_json, is_default FROM saved_views ORDER BY name"
    ).fetchall()
    return templates.TemplateResponse(
        request,
        "settings.html",
        {"views": views},
    )


@app.post("/api/views")
def create_view(payload: dict) -> dict:
    conn = connect()
    name = str(payload.get("name", "")).strip()
    if not name:
        return {"error": "Name is required"}
    filters = json.dumps(payload.get("filters", {}), ensure_ascii=False)
    conn.execute(
        "INSERT INTO saved_views "
        "(name, filters_json, is_default, created_at, updated_at) "
        "VALUES (?, ?, 0, datetime('now'), datetime('now')) "
        "ON CONFLICT(name) DO UPDATE SET "
        "filters_json=excluded.filters_json, updated_at=datetime('now')",
        (name, filters),
    )
    conn.commit()
    return {"ok": True}
