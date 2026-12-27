"""Stateful ScanOrchestrator replacing module-level global mutable state."""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime
from typing import Any

from ...adapters.browser.google_session import GoogleSessionChecker
from ...adapters.browser.notifier import send_resolved_alert
from ...adapters.browser.runtime import MODE as BROWSER_MODE
from ...adapters.browser.runtime import (
    ensure_cdp_chrome,
    is_server_mode,
    launch_local_captcha_browser,
)
from ...adapters.engines import get_engine
from ...core.config import DEFAULT_DELAY_SECONDS, get_settings
from ...core.database import DatabaseManager
from ...core.domain import normalize_domain
from ...core.events import EventBus
from ...core.exceptions import ConflictError, ValidationError
from ..keywords import service as keyword_service
from ..rankings import service as rankings_service
from .engine_runner import EngineScanRunner
from .schemas import CaptchaStatusResponse, ScanLogEntry, ScanStartRequest, ScanStatusResponse


class ScanOrchestrator:
    """Single-process scan state machine & background task coordinator."""

    def __init__(self, db: DatabaseManager, events: EventBus) -> None:
        self.db = db
        self.events = events
        self._lock = asyncio.Lock()
        self._stop_requested = False
        self._is_background_scheduled = False
        self._paused_context: dict[str, Any] | None = None
        self._task: asyncio.Task[Any] | None = None
        self._status = ScanStatusResponse(
            browser_mode=BROWSER_MODE,
            novnc_url=get_settings().novnc_url if is_server_mode() else "",
        )

    def get_status(self) -> ScanStatusResponse:
        return self._status.model_copy(deep=True)

    @property
    def is_busy(self) -> bool:
        return self._status.is_scanning or self._paused_context is not None

    async def start_manual_scan(self, req: ScanStartRequest) -> ScanStatusResponse:
        clean_domain = normalize_domain(req.domain)
        if not clean_domain:
            raise ValidationError("Geçerli bir alan adı zorunludur.")

        keywords = [k.strip() for k in req.keywords if k.strip()]
        if not keywords:
            async with self.db.session_factory() as session:
                pool = await keyword_service.get_keyword_pool(session, clean_domain)
                keywords = pool.keywords
        if not keywords:
            raise ValidationError("Taranacak en az bir anahtar kelime gereklidir.")

        engines = [e.strip().lower() for e in (req.engines or ["google"]) if e.strip()]
        devices = [d.strip().lower() for d in (req.devices or ["desktop"]) if d.strip()]
        for eng in engines:
            get_engine(eng)  # Validate early

        async with self._lock:
            if self._status.is_scanning:
                if self._is_background_scheduled:
                    self._stop_requested = True
                    for _ in range(15):
                        await asyncio.sleep(0.2)
                        if not self._status.is_scanning:
                            break
                else:
                    raise ConflictError(
                        "Zaten devam eden bir tarama var. Önce bitmesini bekleyin veya durdurun."
                    )
            if self._status.is_scanning:
                raise ConflictError("Önceki tarama sonlandırılıyor, lütfen birkaç saniye sonra tekrar deneyin.")

            self._stop_requested = False
            self._is_background_scheduled = False
            self._paused_context = None
            total_steps = len(engines) * len(devices) * len(keywords)
            self._status = ScanStatusResponse(
                state="queued",
                is_scanning=True,
                domain=clean_domain,
                engines=engines,
                devices=devices,
                search_type=req.search_type.lower(),
                limit=req.limit,
                total_keywords=len(keywords),
                total_steps=total_steps,
                completed_steps=0,
                phase_title="Tarama kuyruğa alındı...",
                browser_mode=BROWSER_MODE,
                novnc_url=get_settings().novnc_url if is_server_mode() else "",
                logs=[],
            )
            self._task = asyncio.create_task(
                self._execute_scan(
                    domain=clean_domain,
                    engines=engines,
                    devices=devices,
                    location=req.location,
                    language=req.language,
                    keywords=keywords,
                    search_type=req.search_type.lower(),
                    limit=req.limit,
                )
            )
        return self.get_status()

    async def run_scheduled_scan(
        self,
        *,
        domain: str,
        engine: str,
        device: str,
        location: str,
        language: str,
        search_type: str,
        keywords: list[str],
        limit: int = 30,
    ) -> dict[str, Any]:
        if self.is_busy:
            return {"outcome": "busy", "error": "Başka bir tarama çalışıyor"}
        self._stop_requested = False
        self._is_background_scheduled = True
        devices = ["desktop", "mobile"] if device == "both" else [device]
        engines = [engine]
        self._status = ScanStatusResponse(
            state="queued",
            is_scanning=True,
            domain=domain,
            engines=engines,
            devices=devices,
            search_type=search_type,
            limit=limit,
            total_keywords=len(keywords),
            total_steps=len(engines) * len(devices) * len(keywords),
            phase_title="Zamanlanmış tarama başlatılıyor...",
            browser_mode=BROWSER_MODE,
            novnc_url=get_settings().novnc_url if is_server_mode() else "",
        )
        try:
            return await self._execute_scan(
                domain=domain,
                engines=engines,
                devices=devices,
                location=location,
                language=language,
                keywords=keywords,
                search_type=search_type,
                limit=limit,
            )
        finally:
            self._is_background_scheduled = False

    async def stop_scan(self) -> ScanStatusResponse:
        self._stop_requested = True
        self._paused_context = None
        self._status.state = "stopping" if self._status.is_scanning else "idle"
        self._status.is_scanning = False
        self._status.paused_for_captcha = False
        self._status.blocked_keyword = None
        self._status.phase_title = "Tarama kullanıcı tarafından durduruldu."
        await self.events.broadcast("scan.stopped", {"status": self._status.model_dump()})
        return self.get_status()

    async def clear_logs(self) -> ScanStatusResponse:
        self._status.logs = []
        if not self._status.is_scanning:
            self._status.completed_steps = 0
            self._status.total_steps = 0
            self._status.phase_title = ""
        await self.events.broadcast("scan.cleared", {"status": self._status.model_dump()})
        return self.get_status()

    def get_captcha_status(self) -> CaptchaStatusResponse:
        st = GoogleSessionChecker().state
        return CaptchaStatusResponse(
            blocked=bool(st.get("blocked", False)),
            last_error=st.get("last_error"),
            blocked_at=st.get("blocked_at"),
            resolved_at=st.get("resolved_at"),
            last_check=st.get("last_check"),
            browser_mode=BROWSER_MODE,
            novnc_url=get_settings().novnc_url if is_server_mode() else "",
        )

    async def launch_captcha_solver(self) -> dict[str, Any]:
        if is_server_mode():
            ok = await asyncio.to_thread(ensure_cdp_chrome, "https://www.google.com", True)
            if not ok:
                raise ConflictError("Sunucu CDP tarayıcısı başlatılamadı.")
            return {
                "success": True,
                "mode": "server",
                "message": "Sunucu SEO tarayıcısı hazır.",
                "novnc_url": get_settings().novnc_url,
            }

        if (
            os.name != "nt"
            and sys.platform != "darwin"
            and not os.environ.get("DISPLAY")
            and not os.environ.get("WAYLAND_DISPLAY")
        ):
            raise ValidationError(
                "Headless ortamda grafik ekran yok. Google Custom Search API Havuzu veya alternatif motor kullanın."
            )
        await asyncio.to_thread(launch_local_captcha_browser)
        return {
            "success": True,
            "mode": "embedded",
            "message": "Yerel Chromium doğrulama penceresi açıldı. CAPTCHA'yı çözüp kapattıktan sonra devam ettirin.",
        }

    async def resolve_captcha_and_resume(self) -> dict[str, Any]:
        healthy = await GoogleSessionChecker().is_healthy(force_check=True)
        if not healthy:
            raise ConflictError("Google oturumu hâlâ engelli veya doğrulanamadı.")
        send_resolved_alert()

        ctx = self._paused_context
        self._paused_context = None
        self._status.paused_for_captcha = False
        self._status.blocked_keyword = None

        if ctx:
            self._stop_requested = False
            self._status.is_scanning = True
            self._status.state = "running"
            self._status.phase_title = f"CAPTCHA aşıldı, {ctx['domain']} devam ediyor..."
            await self.events.broadcast("scan.resumed", {"status": self._status.model_dump()})
            self._task = asyncio.create_task(self._execute_scan(**ctx))
            return {
                "success": True,
                "resumed": True,
                "message": f"CAPTCHA çözüldü! Kalan {len(ctx['keywords'])} kelime taranıyor.",
            }
        return {"success": True, "resumed": False, "message": "Google oturumu sağlıklı olarak işaretlendi."}

    async def _execute_scan(
        self,
        *,
        domain: str,
        engines: list[str],
        devices: list[str],
        location: str,
        language: str,
        keywords: list[str],
        search_type: str,
        limit: int,
    ) -> dict[str, Any]:
        self._status.state = "running"
        self._status.started_at = datetime.now(UTC).isoformat()
        await self.events.broadcast("scan.started", {"status": self._status.model_dump()})

        global_step = 0
        combos = [(e, d) for e in engines for d in devices]
        try:
            for eng_name, dev in combos:
                if self._stop_requested:
                    break
                engine = get_engine(eng_name)
                dev_label = "Mobil" if dev == "mobile" else "Masaüstü"
                self._status.current_engine = eng_name
                self._status.current_device = dev
                self._status.phase_title = f"{engine.display_name} ({dev_label}) [{search_type.upper()}]"
                await self.events.broadcast("scan.phase", {"status": self._status.model_dump()})

                runner = EngineScanRunner(
                    db=self.db,
                    engine=engine,
                    domain=domain,
                    keywords=keywords,
                    device=dev,
                    location=location,
                    language=language,
                    max_rank=limit,
                    delay_seconds=DEFAULT_DELAY_SECONDS,
                    search_type=search_type,
                )

                async def _on_progress(
                    _idx: int,
                    _total: int,
                    kw: str,
                    res: Any,
                    _eng: str = eng_name,
                    _dev: str = dev,
                ) -> None:
                    nonlocal global_step
                    global_step += 1
                    self._status.completed_steps = global_step
                    self._status.current_keyword = kw
                    entry = ScanLogEntry(
                        keyword=kw,
                        engine=_eng,
                        device=_dev,
                        found=bool(res.found),
                        rank=res.rank,
                        max_rank=limit,
                        time=datetime.now().strftime("%H:%M:%S"),
                        url=res.url,
                    )
                    self._status.logs.insert(0, entry)
                    if len(self._status.logs) > 80:
                        self._status.logs.pop()
                    await self.events.broadcast(
                        "scan.progress",
                        {"entry": entry.model_dump(), "status": self._status.model_dump()},
                    )

                results = await runner.run(
                    on_progress=_on_progress, should_stop=lambda: self._stop_requested
                )

                if runner.captcha_blocked:
                    clean_res = [r for r in results if not (r.title and "⛔ Google CAPTCHA" in r.title)]
                    if clean_res:
                        async with self.db.session_factory() as session:
                            await rankings_service.record_scan_results(
                                session,
                                domain=domain,
                                engine=eng_name,
                                device=dev,
                                search_type=search_type,
                                location=location,
                                language=language,
                                max_rank=limit,
                                results=clean_res,
                            )
                    rem_kws = keywords[len(clean_res):] or [runner.blocked_keyword or keywords[0]]
                    self._paused_context = {
                        "domain": domain,
                        "engines": engines[engines.index(eng_name):],
                        "devices": devices,
                        "location": location,
                        "language": language,
                        "keywords": rem_kws,
                        "search_type": search_type,
                        "limit": limit,
                    }
                    self._status.state = "paused_captcha"
                    self._status.is_scanning = False
                    self._status.paused_for_captcha = True
                    self._status.blocked_keyword = runner.blocked_keyword
                    self._status.phase_title = f"CAPTCHA Engeli: '{runner.blocked_keyword}'"
                    await self.events.broadcast("scan.captcha_paused", {"status": self._status.model_dump()})
                    return {"outcome": "needs_verification", "error": "CAPTCHA doğrulaması gerekli"}

                if results:
                    async with self.db.session_factory() as session:
                        await rankings_service.record_scan_results(
                            session,
                            domain=domain,
                            engine=eng_name,
                            device=dev,
                            search_type=search_type,
                            location=location,
                            language=language,
                            max_rank=limit,
                            results=results,
                        )

            # Merge scanned keywords into active pool
            async with self.db.session_factory() as session:
                pool = await keyword_service.get_keyword_pool(session, domain)
                merged = list(pool.keywords)
                seen = {k.lower() for k in merged}
                for kw in keywords:
                    if kw.lower() not in seen:
                        merged.append(kw)
                        seen.add(kw.lower())
                await keyword_service.save_keyword_pool(session, domain, keywords=merged)

            outcome = "stopped" if self._stop_requested else "completed"
            self._status.state = "idle"
            self._status.is_scanning = False
            self._status.phase_title = "Tarama tamamlandı" if outcome == "completed" else "Tarama durduruldu"
            await self.events.broadcast(
                "scan.completed", {"domain": domain, "outcome": outcome, "status": self._status.model_dump()}
            )
            return {"outcome": outcome}
        except Exception as exc:
            self._status.state = "idle"
            self._status.is_scanning = False
            self._status.phase_title = f"Hata: {exc}"
            await self.events.broadcast("scan.error", {"error": str(exc), "status": self._status.model_dump()})
            return {"outcome": "failed", "error": str(exc)}
        finally:
            if not self._status.paused_for_captcha:
                self._status.is_scanning = False
                self._status.state = "idle"
                self._stop_requested = False
