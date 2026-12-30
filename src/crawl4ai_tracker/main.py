"""FastAPI application factory, lifespan background scheduler, WebSocket hub, and SPA serving."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import APIRouter, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.routing import Route

from . import __version__
from .core.config import Settings, get_settings
from .core.database import DatabaseManager
from .core.events import EventBus
from .core.exceptions import register_exception_handlers
from .core.migrate_legacy import migrate_legacy_reports
from .modules.agent_api import settings_service as agent_settings_service
from .modules.agent_api.mcp_server import build_mcp_server
from .modules.agent_api.router import router as agent_api_router
from .modules.agent_api.security import (
    AgentRuntimeConfig,
    McpAuthMiddleware,
    SlidingWindowLimiter,
)
from .modules.agent_api.settings_router import router as agent_settings_router
from .modules.backlinks.router import router as backlinks_router
from .modules.indexnow.router import router as indexnow_router
from .modules.keywords import service as keywords_service
from .modules.keywords.router import router as keywords_router
from .modules.projects.router import router as projects_router
from .modules.rankings.router import router as rankings_router
from .modules.scanner.orchestrator import ScanOrchestrator
from .modules.scanner.router import router as scanner_router
from .modules.scheduler import service as scheduler_service
from .modules.scheduler.router import router as scheduler_router
from .modules.system import browser_settings as browser_settings_service
from .modules.system.router import router as system_router
from .modules.system.updater import UpdateManager
from .modules.vault.router import router as vault_router


async def _scheduler_loop(app: FastAPI, poll_seconds: int) -> None:
    db: DatabaseManager = app.state.db
    scanner: ScanOrchestrator = app.state.scanner
    while True:
        try:
            if not scanner.is_busy:
                async with db.session_factory() as session:
                    claimed = await scheduler_service.claim_due_schedule(session)
                if claimed is not None:
                    sched, token = claimed
                    async with db.session_factory() as session:
                        pool = await keywords_service.get_keyword_pool(session, sched.domain)
                    if not pool.keywords:
                        result = {"outcome": "skipped", "error": "Anahtar kelime yok"}
                    else:
                        result = await scanner.run_scheduled_scan(
                            domain=sched.domain,
                            engine=sched.engine,
                            device=sched.device,
                            location=sched.location,
                            language=sched.language,
                            search_type=sched.search_type,
                            keywords=pool.keywords,
                        )
                    async with db.session_factory() as session:
                        await scheduler_service.finish_schedule(
                            session,
                            sched.domain,
                            token,
                            outcome=result.get("outcome", "failed"),
                            error=result.get("error"),
                        )
        except asyncio.CancelledError:
            break
        except Exception as exc:
            print(f"[Scheduler] Tick error: {exc}")
        try:
            await asyncio.sleep(poll_seconds)
        except asyncio.CancelledError:
            break


def create_app(
    *,
    settings: Settings | None = None,
    database_url: str | None = None,
    enable_scheduler: bool | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    run_scheduler = cfg.enable_scheduler if enable_scheduler is None else enable_scheduler
    agent_limiter = SlidingWindowLimiter(
        general_rpm=cfg.agent_rate_limit_rpm,
        expensive_rpm=cfg.agent_expensive_rpm,
    )
    agent_runtime = AgentRuntimeConfig.from_settings(cfg)
    app_ref: list[FastAPI] = []

    mcp_server = build_mcp_server(
        db_getter=lambda: app_ref[0].state.db,
        scanner_getter=lambda: getattr(app_ref[0].state, "scanner", None),
        settings_getter=lambda: cfg,
    )
    mcp_http_app = mcp_server.streamable_http_app()
    protected_mcp = McpAuthMiddleware(
        mcp_http_app,
        settings_getter=lambda: cfg,
        limiter_getter=lambda: agent_limiter,
        runtime_getter=lambda: agent_runtime,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db = DatabaseManager(database_url=database_url or cfg.resolved_database_url())
        await db.init_schema()
        async with db.session_factory() as session:
            await migrate_legacy_reports(session, cfg.legacy_reports_dir)
            await agent_settings_service.sync_runtime_from_db(
                session, cfg=cfg, runtime=agent_runtime, limiter=agent_limiter
            )
            await browser_settings_service.sync_browser_runtime_from_db(session)

        events = EventBus()
        scanner = ScanOrchestrator(db=db, events=events)
        updater = UpdateManager(db=db, events=events, settings=cfg)
        app.state.settings = cfg
        app.state.agent_limiter = agent_limiter
        app.state.agent_runtime = agent_runtime
        app.state.mcp_server = mcp_server
        app.state.db = db
        app.state.events = events
        app.state.scanner = scanner
        app.state.updater = updater

        sched_task: asyncio.Task[None] | None = None
        if run_scheduler:
            sched_task = asyncio.create_task(_scheduler_loop(app, cfg.scheduler_poll_seconds))

        mcp_ready = asyncio.Event()
        mcp_stop = asyncio.Event()

        async def _run_mcp_manager() -> None:
            async with mcp_server.session_manager.run():
                mcp_ready.set()
                await mcp_stop.wait()

        mcp_task = asyncio.create_task(_run_mcp_manager())
        await mcp_ready.wait()

        try:
            yield
        finally:
            mcp_stop.set()
            with suppress(asyncio.CancelledError):
                await mcp_task
            if sched_task is not None:
                sched_task.cancel()
                with suppress(asyncio.CancelledError):
                    await sched_task
            await db.dispose()

    app = FastAPI(
        title=cfg.app_name,
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app_ref.append(app)
    app.state.settings = cfg
    app.state.agent_limiter = agent_limiter
    app.state.agent_runtime = agent_runtime

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)

    api_v1 = APIRouter(prefix="/api/v1")
    for sub in (
        system_router,
        projects_router,
        rankings_router,
        scanner_router,
        keywords_router,
        scheduler_router,
        indexnow_router,
        backlinks_router,
        vault_router,
        agent_api_router,
        agent_settings_router,
    ):
        api_v1.include_router(sub)
    app.include_router(api_v1)

    for mcp_path in ("/mcp", "/mcp/"):
        app.router.routes.append(
            Route(
                mcp_path,
                endpoint=protected_mcp,
                methods=["GET", "POST", "DELETE", "OPTIONS"],
                include_in_schema=False,
            )
        )

    @app.websocket("/ws/events")
    async def websocket_events(websocket: WebSocket) -> None:
        bus: EventBus = app.state.events
        scanner: ScanOrchestrator = app.state.scanner
        await bus.connect(websocket)
        try:
            await websocket.send_json({"type": "scan.snapshot", "status": scanner.get_status().model_dump()})
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            bus.disconnect(websocket)

    _mount_spa(app, cfg.web_dist_dir)
    return app


def _mount_spa(app: FastAPI, dist_dir: Path) -> None:
    """Serve built Vite SPA assets and history-fallback all dedicated page URLs to index.html."""
    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="spa-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        if full_path == "mcp" or full_path.startswith(("api/", "ws/", "mcp/")):
            return JSONResponse({"success": False, "error": "Not found"}, status_code=404)

        candidate = dist_dir / full_path
        if full_path and candidate.is_file() and dist_dir.resolve() in candidate.resolve().parents:
            return FileResponse(candidate)

        index_file = dist_dir / "index.html"
        if index_file.is_file():
            return FileResponse(index_file)
        return JSONResponse(
            {
                "message": "Crawl4AI Tracker API v2 aktif. Frontend henüz derlenmedi: 'pnpm --dir web run build'",
                "docs": "/api/docs",
            }
        )


app = create_app()
