import datetime
import json
import os
import re
import webbrowser
from datetime import date
from pathlib import Path

import typer

from job_radar.db import connect
from job_radar.models import RawOffer
from job_radar.normalize.company_type import classify_company
from job_radar.normalize.contract import normalize_contract
from job_radar.normalize.dedupe import dedupe_key
from job_radar.normalize.groups import offer_groups
from job_radar.normalize.location import normalize_location
from job_radar.normalize.salary import salary_to_monthly
from job_radar.normalize.seniority import normalize_seniority
from job_radar.normalize.skills import normalize_skill
from job_radar.sources.justjoin import JustJoinSource

app = typer.Typer(add_completion=False)
schedule_app = typer.Typer(help="Manage the LaunchAgent schedule.")
app.add_typer(schedule_app, name="schedule")


@app.command()
def init() -> None:
    """Create the database schema and load initial configuration."""
    from job_radar.initialize import initialize

    tables = initialize()
    from sqlalchemy import func, select

    from job_radar.database import get_engine
    from job_radar.schema import instruments

    with get_engine().connect() as connection:
        instrument_count = connection.scalar(
            select(func.count()).select_from(instruments)
        )
    typer.echo(f"Initialized {len(tables)} tables: {', '.join(tables)}")
    typer.echo(f"Loaded {instrument_count} instruments.")


def _amount(entry: dict, bound: str) -> float | None:
    value = entry.get(f"{bound}PerUnit")
    if value is None:
        value = entry.get(bound)
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise RuntimeError(f"Invalid JustJoin salary amount: {value!r}") from exc


def _normalized_salaries(offer: RawOffer) -> list[dict]:
    originals = [
        entry
        for entry in offer.salaries
        if entry.get("currencySource") in (None, "original")
    ]
    priced = [
        entry
        for entry in originals
        if _amount(entry, "from") is not None or _amount(entry, "to") is not None
    ]
    if not priced:
        normalize_contract([str(entry.get("type") or "") for entry in originals])
        return []

    salaries = []
    for entry in priced:
        contract = normalize_contract(str(entry.get("type") or ""))
        period = str(entry.get("unit") or "month").lower()
        currency = str(entry.get("currency") or "PLN").upper()
        currency_entry = entry
        if currency != "PLN":
            currency_entry = next(
                (
                    candidate
                    for candidate in offer.salaries
                    if candidate.get("currency") == "PLN"
                    and candidate.get("type") == entry.get("type")
                    and str(candidate.get("unit") or "").lower() == period
                ),
                {},
            )

        raw_min = _amount(entry, "from")
        raw_max = _amount(entry, "to")
        pln_min = _amount(currency_entry, "from")
        pln_max = _amount(currency_entry, "to")
        min_month, min_hour = (
            salary_to_monthly(pln_min, period, "PLN", 1)
            if pln_min is not None
            else (None, None)
        )
        max_month, max_hour = (
            salary_to_monthly(pln_max, period, "PLN", 1)
            if pln_max is not None
            else (None, None)
        )
        gross = entry.get("gross")
        salaries.append(
            {
                "contract": contract,
                "min_raw": raw_min,
                "max_raw": raw_max,
                "currency": currency,
                "period": period,
                "gross_net": "gross"
                if gross is True
                else "net"
                if gross is False
                else "unknown",
                "min_pln_month": min_month,
                "max_pln_month": max_month,
                "min_pln_hour": min_hour,
                "max_pln_hour": max_hour,
            }
        )
    return salaries


def _normalized_locations(offer: RawOffer) -> list[dict]:
    source_locations = offer.locations or ([{"city": offer.city}] if offer.city else [])
    locations = []
    seen = set()
    for location in source_locations:
        city = str(location.get("city") or offer.city or "").strip()
        if not city and offer.work_mode.lower() == "remote":
            city = "Remote"
        normalized = normalize_location(
            city or "unknown", str(location.get("country") or "Poland")
        )
        key = (normalized["city"], normalized["country"])
        if key not in seen:
            locations.append(normalized)
            seen.add(key)
    return locations


def _normalized_skills(offer: RawOffer) -> list[dict]:
    skills = []
    seen = set()
    for skill in offer.skills:
        raw_skill = str(skill["name"]).strip()
        kind = skill["kind"]
        normalized = normalize_skill(raw_skill)
        key = (normalized, kind)
        if raw_skill and key not in seen:
            skills.append({"skill": normalized, "raw_skill": raw_skill, "kind": kind})
            seen.add(key)
    return skills


def _normalize_offer(offer: RawOffer) -> dict:
    salaries = _normalized_salaries(offer)
    skills = _normalized_skills(offer)
    first_salary = next(
        (
            salary
            for salary in salaries
            if salary["min_pln_month"] is not None
            or salary["max_pln_month"] is not None
        ),
        None,
    )
    salary_key = (
        (first_salary["min_pln_month"] or 0, first_salary["max_pln_month"] or 0)
        if first_salary
        else None
    )
    normalized_skills = list(dict.fromkeys(skill["skill"] for skill in skills))
    return {
        "company_type": classify_company(offer.company, offer.description),
        "seniority": normalize_seniority(offer.seniority, offer.title),
        "work_mode": offer.work_mode.lower(),
        "language_of_ad": offer.language_of_ad,
        "locations": _normalized_locations(offer),
        "salaries": salaries,
        "skills": skills,
        "groups": offer_groups(offer.title, normalized_skills, offer.description),
        "dedupe_key": dedupe_key(offer.company, offer.title, salary_key),
    }


def _salary_midpoint(salary: dict) -> float | None:
    values = [
        value
        for value in (salary["min_pln_month"], salary["max_pln_month"])
        if value is not None
    ]
    return sum(values) / len(values) if values else None


def _salary_drop_is_suspicious(
    conn, offer_id: str, current_salaries: list[dict]
) -> bool:
    previous_salaries = conn.execute(
        "SELECT contract, period, gross_net, min_pln_month, max_pln_month "
        "FROM salaries WHERE offer_id = ?",
        (offer_id,),
    ).fetchall()
    previous_by_key = {
        (row["contract"], row["period"], row["gross_net"]): dict(row)
        for row in previous_salaries
    }
    for current in current_salaries:
        key = (current["contract"], current["period"], current["gross_net"])
        previous = previous_by_key.get(key)
        if previous is None:
            continue
        old_midpoint = _salary_midpoint(previous)
        new_midpoint = _salary_midpoint(current)
        if (
            old_midpoint
            and new_midpoint is not None
            and new_midpoint <= old_midpoint * 0.4
        ):
            return True
    return False


def _store_offer(conn, offer: RawOffer, today: str) -> str:
    normalized = _normalize_offer(offer)
    offer_id = f"{offer.source}:{offer.external_id}"
    status = (
        "suspicious"
        if _salary_drop_is_suspicious(conn, offer_id, normalized["salaries"])
        else "active"
    )
    conn.execute(
        "INSERT INTO offers "
        "(id, source, url, title, company, company_type, seniority, work_mode, "
        "language_of_ad, description, first_seen, last_seen, dedupe_key, status) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET source=excluded.source, url=excluded.url, "
        "title=excluded.title, company=excluded.company, "
        "company_type=excluded.company_type, seniority=excluded.seniority, "
        "work_mode=excluded.work_mode, language_of_ad=excluded.language_of_ad, "
        "description=excluded.description, last_seen=excluded.last_seen, "
        "dedupe_key=excluded.dedupe_key, status=excluded.status, closed_at=NULL",
        (
            offer_id,
            offer.source,
            offer.url,
            offer.title,
            offer.company,
            normalized["company_type"],
            normalized["seniority"],
            normalized["work_mode"],
            normalized["language_of_ad"],
            offer.description,
            today,
            today,
            normalized["dedupe_key"],
            status,
        ),
    )
    for table in ("offer_locations", "salaries", "skills", "offer_groups"):
        conn.execute(f"DELETE FROM {table} WHERE offer_id = ?", (offer_id,))

    conn.executemany(
        "INSERT INTO offer_locations (offer_id, city, country, is_poland) "
        "VALUES (?, ?, ?, ?)",
        [
            (offer_id, location["city"], location["country"], location["is_poland"])
            for location in normalized["locations"]
        ],
    )
    conn.executemany(
        "INSERT INTO salaries "
        "(offer_id, contract, min_raw, max_raw, currency, period, gross_net, "
        "min_pln_month, max_pln_month, min_pln_hour, max_pln_hour) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                offer_id,
                salary["contract"],
                salary["min_raw"],
                salary["max_raw"],
                salary["currency"],
                salary["period"],
                salary["gross_net"],
                salary["min_pln_month"],
                salary["max_pln_month"],
                salary["min_pln_hour"],
                salary["max_pln_hour"],
            )
            for salary in normalized["salaries"]
        ],
    )
    conn.executemany(
        "INSERT INTO skills (offer_id, skill, raw_skill, kind) VALUES (?, ?, ?, ?)",
        [
            (offer_id, skill["skill"], skill["raw_skill"], skill["kind"])
            for skill in normalized["skills"]
        ],
    )
    conn.executemany(
        'INSERT INTO offer_groups (offer_id, "group") VALUES (?, ?)',
        [(offer_id, group) for group in normalized["groups"]],
    )
    conn.execute(
        "INSERT OR REPLACE INTO snapshots (date, offer_id) VALUES (?, ?)",
        (today, offer_id),
    )
    return offer_id


@app.command()
def collect(force: bool = typer.Option(False, "--force")) -> None:
    """Collect offers from configured sources."""
    conn = connect()
    today = date.today().isoformat()
    if not force:
        prior = conn.execute(
            "SELECT 1 FROM runs WHERE source='justjoin' AND status='ok' "
            "AND tracking_complete=1 "
            "AND date(started_at)=? LIMIT 1",
            (today,),
        ).fetchone()
        if prior:
            typer.echo("Already collected successfully today; use --force to repeat.")
            conn.close()
            return

    started = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    source = JustJoinSource()
    try:
        offers = source.fetch()
    except Exception as exc:
        with conn:
            conn.execute(
                "INSERT INTO runs "
                "(started_at, finished_at, source, offers_count, status, error) "
                "VALUES (?, datetime('now'), ?, 0, 'failed', ?)",
                (started, source.name, str(exc)),
            )
        conn.close()
        typer.echo(f"Collection failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    with conn:
        cursor = conn.execute(
            "INSERT INTO runs "
            "(started_at, finished_at, source, offers_count, status, error, tracking_complete) "
            "VALUES (?, datetime('now'), ?, ?, 'ok', NULL, 1)",
            (started, source.name, len(offers)),
        )
        run_id = cursor.lastrowid
        previous_run = conn.execute(
            "SELECT id FROM runs WHERE source = ? AND status = 'ok' "
            "AND tracking_complete = 1 AND id < ? ORDER BY id DESC LIMIT 1",
            (source.name, run_id),
        ).fetchone()
        for offer in offers:
            offer_id = _store_offer(conn, offer, today)
            conn.execute(
                "INSERT INTO run_offers (run_id, offer_id) VALUES (?, ?)",
                (run_id, offer_id),
            )
        if previous_run:
            conn.execute(
                "UPDATE offers SET closed_at = ? WHERE source = ? "
                "AND closed_at IS NULL "
                "AND NOT EXISTS (SELECT 1 FROM run_offers current "
                "WHERE current.run_id = ? AND current.offer_id = offers.id) "
                "AND NOT EXISTS (SELECT 1 FROM run_offers previous "
                "WHERE previous.run_id = ? AND previous.offer_id = offers.id)",
                (today, source.name, run_id, previous_run["id"]),
            )
    conn.close()
    typer.echo(f"Collected {len(offers)} offers from JustJoin.")


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8765) -> None:
    """Start the local web panel."""
    webbrowser.open(f"http://{host}:{port}")
    os.execvp(
        "uvicorn",
        ["uvicorn", "job_radar.web.app:app", "--host", host, "--port", str(port)],
    )


@app.command()
def report(view: str = "default", days: int = 7, out: str | None = None) -> None:
    """Export an autonomous HTML report."""
    from job_radar.db import connect

    conn = connect()
    root = Path(__file__).resolve().parents[2]
    output_dir = Path(out).expanduser() if out else root / "reports"
    output_dir.mkdir(parents=True, exist_ok=True)
    end = date.today()
    start = end - __import__("datetime").timedelta(days=days - 1)
    rows = conn.execute(
        "SELECT title, company, url, seniority, first_seen "
        "FROM offers WHERE closed_at IS NULL ORDER BY first_seen DESC"
    ).fetchall()
    chart_js = (root / "src/job_radar/web/static/vendor/chart.umd.min.js").read_text()
    data = json.dumps([dict(row) for row in rows], ensure_ascii=False)
    safe_view = re.sub(r"[^a-zA-Z0-9_-]+", "-", view)
    output = (
        output_dir / f"job-radar_{safe_view}_{start.isoformat()}_{end.isoformat()}.html"
    )
    output.write_text(
        f"""<!doctype html><html lang="ru"><meta charset="utf-8"><title>job-radar report</title>
<style>body{{font-family:sans-serif;margin:24px}}table{{border-collapse:collapse;width:100%}}th,td{{padding:8px;border-bottom:1px solid #ddd}}@media(prefers-color-scheme:dark){{body{{background:#111;color:#eee}}}}</style>
<h1>job-radar: {view}</h1><p>Период: {start.isoformat()} — {end.isoformat()}</p>
<canvas id="chart" height="120"></canvas><table><thead><tr><th>Вакансия</th><th>Компания</th><th>Уровень</th></tr></thead>
<tbody id="rows"></tbody></table><script>{chart_js}</script><script>
const data={data};document.querySelector("#rows").innerHTML=data.map(r=>'<tr><td><a href="'+r.url+'" target="_blank">'+r.title+'</a></td><td>'+r.company+'</td><td>'+r.seniority+'</td></tr>').join("");
new Chart(document.querySelector("#chart"),{{type:"bar",data:{{labels:["Активные объявления"],datasets:[{{label:"Вакансии",data:[data.length],backgroundColor:"#6750a4"}}]}}}});
</script></html>""",
        encoding="utf-8",
    )
    typer.echo(str(output))


@app.command()
def desktop_link() -> None:
    """Create a Desktop symlink to reports."""
    project_root = Path(__file__).resolve().parents[2]
    target = project_root / "reports"
    target.mkdir(parents=True, exist_ok=True)
    link = Path.home() / "Desktop" / "job-radar-reports"
    link.unlink(missing_ok=True)
    link.symlink_to(target, target_is_directory=True)
    typer.echo(str(link))


@app.command()
def status() -> None:
    """Show the latest collection runs."""
    conn = connect()
    rows = conn.execute(
        "SELECT source, started_at, finished_at, offers_count, status, error "
        "FROM runs ORDER BY id DESC LIMIT 20"
    ).fetchall()
    if not rows:
        typer.echo("No collection runs.")
        return
    for row in rows:
        typer.echo(
            f"{row['started_at']} {row['source']} "
            f"{row['offers_count']} offers {row['status']}"
            f"{' — ' + row['error'] if row['error'] else ''}"
        )


@app.command()
@schedule_app.command("install")
def schedule_install(time: str = typer.Option("18:00", "--time")) -> None:
    """Install a LaunchAgent that runs collection daily."""
    project_root = Path(__file__).resolve().parents[2]
    python = project_root / ".venv/bin/python"
    hour, minute = (int(part) for part in time.split(":"))
    plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.job-radar.daily</string>
<key>ProgramArguments</key><array><string>{python}</string><string>-m</string><string>job_radar.cli</string><string>collect</string></array>
<key>WorkingDirectory</key><string>{project_root}</string>
<key>StartCalendarInterval</key><dict><key>Hour</key><integer>{hour}</integer><key>Minute</key><integer>{minute}</integer></dict>
<key>StandardOutPath</key><string>{project_root}/logs/collect.log</string>
<key>StandardErrorPath</key><string>{project_root}/logs/collect.log</string>
</dict></plist>"""
    launch_agents = Path.home() / "Library/LaunchAgents"
    launch_agents.mkdir(parents=True, exist_ok=True)
    path = launch_agents / "com.job-radar.daily.plist"
    path.write_text(plist)
    import subprocess

    subprocess.run(["launchctl", "unload", str(path)], check=False)
    subprocess.run(["launchctl", "load", str(path)], check=True)
    typer.echo(str(path))


@schedule_app.command("uninstall")
def schedule_uninstall() -> None:
    path = Path.home() / "Library/LaunchAgents/com.job-radar.daily.plist"
    if path.exists():
        import subprocess

        subprocess.run(["launchctl", "unload", str(path)], check=False)
        path.unlink()
    typer.echo("Schedule removed.")


@schedule_app.command("status")
def schedule_status() -> None:
    path = Path.home() / "Library/LaunchAgents/com.job-radar.daily.plist"
    typer.echo("installed" if path.exists() else "not installed")


if __name__ == "__main__":
    app()
