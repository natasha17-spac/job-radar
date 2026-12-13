import json
import os
import re
import time
import webbrowser
from datetime import date
from pathlib import Path

import typer

from job_radar.db import connect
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


@app.command()
def collect(force: bool = typer.Option(False, "--force")) -> None:
    """Collect offers from configured sources."""
    conn = connect()
    today = date.today().isoformat()
    if not force:
        prior = conn.execute(
            "SELECT 1 FROM runs WHERE source='justjoin' AND status='ok' "
            "AND date(started_at)=? LIMIT 1",
            (today,),
        ).fetchone()
        if prior:
            typer.echo("Already collected successfully today; use --force to repeat.")
            return

    started = date.today().isoformat()
    source = JustJoinSource()
    offers = []
    try:
        time.sleep(1)
        offers = source.fetch()
        status = "ok"
        error = None
    except Exception as exc:
        status = "failed"
        error = str(exc)

    conn.execute(
        "INSERT INTO runs (started_at, finished_at, source, offers_count, status, error) "
        "VALUES (?, datetime('now'), ?, ?, ?, ?)",
        (started, source.name, len(offers), status, error),
    )

    if status == "ok":
        seen_ids = set()
        for offer in offers:
            seen_ids.add(f"justjoin:{offer.external_id}")
            conn.execute(
                "INSERT INTO offers "
                "(id, source, url, title, company, company_type, seniority, work_mode, "
                "language_of_ad, description, first_seen, last_seen, dedupe_key) "
                "VALUES (?, ?, ?, ?, ?, 'unknown', 'unknown', ?, 'unknown', '', ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET last_seen=excluded.last_seen, "
                "url=excluded.url, title=excluded.title, company=excluded.company",
                (
                    f"justjoin:{offer.external_id}",
                    offer.source,
                    offer.url,
                    offer.title,
                    offer.company,
                    offer.work_mode,
                    today,
                    today,
                    f"{offer.company.lower()}|{offer.title.lower()}|unknown",
                ),
            )
            conn.execute(
                "INSERT OR REPLACE INTO snapshots (date, offer_id) VALUES (?, ?)",
                (today, f"justjoin:{offer.external_id}"),
            )
        conn.commit()
        typer.echo(f"Collected {len(offers)} offers from JustJoin.")
    else:
        conn.commit()
        typer.echo(f"Collection failed: {error}", err=True)
        raise typer.Exit(code=1)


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
