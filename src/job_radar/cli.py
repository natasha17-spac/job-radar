import os
import webbrowser

import typer

app = typer.Typer(add_completion=False)


@app.command()
def collect(force: bool = typer.Option(False, "--force")) -> None:
    """Collect offers from configured sources."""
    typer.echo("Collect is not implemented yet." if not force else "Collect forced.")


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
    typer.echo(f"Report export is not implemented yet: view={view}, days={days}, out={out}")


@app.command()
def desktop_link() -> None:
    """Create a Desktop symlink to reports."""
    typer.echo("Desktop link is not implemented yet.")


@app.command()
def status() -> None:
    """Show the latest collection runs."""
    typer.echo("Status is not implemented yet.")


@app.command()
def schedule(action: str) -> None:
    """Manage the LaunchAgent schedule."""
    typer.echo(f"Schedule action is not implemented yet: {action}")
