"""Modern CLI entrypoint for Crawl4AI Tracker (serve, doctor, migrate-legacy, export-openapi)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from .core.config import get_settings
from .core.database import DatabaseManager
from .core.migrate_legacy import migrate_legacy_reports
from .core.supervisor import run_supervised_server
from .main import create_app
from .modules.system.service import get_system_health

app = typer.Typer(name="crawl4ai-tracker", help="Crawl4AI SEO Rank Tracker CLI")
console = Console()


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", help="Bind host"),
    port: int = typer.Option(8080, help="Bind port"),
    reload: bool = typer.Option(False, help="Enable uvicorn auto-reload"),
) -> None:
    """Start the FastAPI + SPA admin dashboard server."""
    console.print(f"[bold cyan]Crawl4AI Tracker v2[/bold cyan] → http://{host}:{port}")
    uvicorn.run(
        "crawl4ai_tracker.main:app",
        host=host,
        port=port,
        reload=reload,
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


@app.command()
def supervise(
    host: str = typer.Option("0.0.0.0", help="Bind host"),
    port: int = typer.Option(8080, help="Bind port"),
) -> None:
    """Start supervised FastAPI + SPA server with container-less hot-restart self-updates."""
    raise typer.Exit(code=run_supervised_server(host=host, port=port))


@app.command()
def doctor(
    quick: bool = typer.Option(True, "--quick/--full", help="Skip live headless crawl probe when quick"),
) -> None:
    """Verify Python packages, Playwright Chromium, and SQLite database health."""

    async def _run() -> int:
        db = DatabaseManager()
        await db.init_schema()
        async with db.session_factory() as session:
            health = await get_system_health(session, active_ws=0)
        await db.dispose()

        table = Table(title="Crawl4AI Tracker Sistem Sağlığı")
        table.add_column("Kontrol")
        table.add_column("Durum")
        table.add_column("Detay")
        for c in health.checks:
            table.add_row(c.name, "[green]OK[/green]" if c.ok else "[red]HATA[/red]", c.detail)
        console.print(table)

        ok = health.healthy
        if ok and not quick:
            from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig

            browser = BrowserConfig(headless=True, extra_args=["--no-sandbox", "--disable-dev-shm-usage"])
            run_cfg = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, page_timeout=30000)
            async with AsyncWebCrawler(config=browser) as crawler:
                res = await crawler.arun("https://example.com", config=run_cfg)
            probe_ok = bool(res.success) and "Example Domain" in (res.html or "")
            console.print(f"Crawl4AI Canlı Probe: {'[green]OK[/green]' if probe_ok else '[red]HATA[/red]'}")
            ok = ok and probe_ok
        return 0 if ok else 1

    raise typer.Exit(code=asyncio.run(_run()))


@app.command("migrate-legacy")
def migrate_legacy() -> None:
    """Import legacy reports/<domain>/* JSON/TXT files into SQLite."""

    async def _run() -> None:
        settings = get_settings()
        db = DatabaseManager()
        await db.init_schema()
        async with db.session_factory() as session:
            stats = await migrate_legacy_reports(session, settings.legacy_reports_dir)
        await db.dispose()
        console.print(f"[green]Migrasyon tamamlandı:[/green] {stats}")

    asyncio.run(_run())


@app.command("export-openapi")
def export_openapi(
    output: Path = typer.Option(Path("web/openapi.json"), help="Target OpenAPI JSON path"),
) -> None:
    """Export FastAPI OpenAPI 3.1 schema for TypeScript client codegen."""
    application = create_app(enable_scheduler=False)
    schema = application.openapi()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(schema, indent=2, ensure_ascii=False), encoding="utf-8")
    console.print(f"[green]OpenAPI şeması dışa aktarıldı:[/green] {output}")


@app.command()
def mcp(
    database_url: str | None = typer.Option(
        None, "--database-url", help="Optional SQLAlchemy SQLite database URL override"
    ),
) -> None:
    """Start Crawl4AI Tracker MCP server over stdio for local AI agents (Claude, Cursor, etc.)."""
    from .modules.agent_api.mcp_server import run_stdio_mcp

    run_stdio_mcp(database_url=database_url)


if __name__ == "__main__":
    app()
