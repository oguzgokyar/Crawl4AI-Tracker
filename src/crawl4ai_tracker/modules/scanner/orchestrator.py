"""Stateful ScanOrchestrator with cross-engine parallelism and exact CAPTCHA resume."""

from __future__ import annotations

import asyncio
import os
import sys
import urllib.parse
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from ...adapters.browser.google_session import GoogleSessionChecker
from ...adapters.browser.notifier import send_resolved_alert
from ...adapters.browser.runtime import MODE as BROWSER_MODE
from ...adapters.browser.runtime import (
    ensure_cdp_chrome,
    is_captcha_browser_open,
    is_server_mode,
    launch_local_captcha_browser,
)
from ...adapters.engines import get_engine
from ...adapters.engines.base import KeywordRankResult
from ...core.config import DEFAULT_DELAY_SECONDS, LOCATIONS, get_settings
from ...core.database import DatabaseManager
from ...core.domain import normalize_domain
from ...core.events import EventBus
from ...core.exceptions import ConflictError, ValidationError
from ..keywords import service as keyword_service
from ..rankings import service as rankings_service
from .engine_runner import EngineScanRunner
from .schemas import (
    ActiveScanTarget,
    CaptchaStatusResponse,
    ScanLogEntry,
    ScanStartRequest,
    ScanStatusResponse,
)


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

    @staticmethod
    def _build_jobs(
        engines: list[str], devices: list[str], keywords: list[str]
    ) -> list[dict[str, Any]]:
        return [
            {"engine": eng, "device": dev, "keywords": list(keywords)}
            for eng in engines
            for dev in devices
        ]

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
                raise ConflictError(
                    "Önceki tarama sonlandırılıyor, lütfen birkaç saniye sonra tekrar deneyin."
                )

            self._stop_requested = False
            self._is_background_scheduled = False
            self._paused_context = None
            jobs = self._build_jobs(engines, devices, keywords)
            total_steps = sum(len(j["keywords"]) for j in jobs)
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
                self._execute_jobs(
                    domain=clean_domain,
                    jobs=jobs,
                    all_keywords=keywords,
                    location=req.location,
                    language=req.language,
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
        jobs = self._build_jobs(engines, devices, keywords)
        self._status = ScanStatusResponse(
            state="queued",
            is_scanning=True,
            domain=domain,
            engines=engines,
            devices=devices,
            search_type=search_type,
            limit=limit,
            total_keywords=len(keywords),
            total_steps=sum(len(j["keywords"]) for j in jobs),
            phase_title="Zamanlanmış tarama başlatılıyor...",
            browser_mode=BROWSER_MODE,
            novnc_url=get_settings().novnc_url if is_server_mode() else "",
        )
        try:
            return await self._execute_jobs(
                domain=domain,
                jobs=jobs,
                all_keywords=keywords,
                location=location,
                language=language,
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
        self._status.active_targets = []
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

    def _captcha_verify_url(self) -> tuple[str, str]:
        ctx = self._paused_context or {}
        kw = (self._status.blocked_keyword or "seo").strip() or "seo"
        lang = str(ctx.get("language") or "tr").lower()
        loc = str(ctx.get("location") or "tr").lower()
        gl = LOCATIONS.get(loc, LOCATIONS["tr"]).get("google_gl", "tr")
        q = urllib.parse.quote(kw)
        return f"https://www.google.com/search?q={q}&hl={lang}&gl={gl}", lang

    async def launch_captcha_solver(self) -> dict[str, Any]:
        target_url, lang = self._captcha_verify_url()
        if is_server_mode():
            ok = await asyncio.to_thread(ensure_cdp_chrome, target_url, True)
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
                "Headless ortamda grafik ekran yok. Serper.dev API Havuzu veya alternatif motor kullanın."
            )
        res = await asyncio.to_thread(launch_local_captcha_browser, target_url, lang)
        if res.get("already_open"):
            return {
                "success": True,
                "mode": "embedded",
                "message": "Doğrulama tarayıcısı zaten açık. CAPTCHA'yı çözüp pencereyi kapattıktan sonra devam ettirin.",
            }
        return {
            "success": True,
            "mode": "embedded",
            "message": "Yerel Chromium doğrulama penceresi açıldı. CAPTCHA'yı çözüp pencereyi kapattıktan sonra devam ettirin.",
        }

    async def resolve_captcha_and_resume(self) -> dict[str, Any]:
        if not is_server_mode() and is_captcha_browser_open():
            raise ConflictError(
                "Doğrulama tarayıcısı hâlâ açık. CAPTCHA'yı çözdükten sonra tarayıcı penceresini kapatıp tekrar 'Çözdüm, Devam Ettir' butonuna basın."
            )

        target_url, lang = self._captcha_verify_url()
        checker = GoogleSessionChecker()
        healthy = await checker.is_healthy(
            force_check=True, test_url=target_url, language=lang
        )
        if not healthy:
            reason = str(checker.state.get("last_error") or "")
            if reason == "captcha_browser_still_open":
                raise ConflictError(
                    "Doğrulama tarayıcısı hâlâ açık. Pencereyi kapatıp tekrar deneyin."
                )
            if reason == "google_consent_required":
                raise ConflictError(
                    "Google çerez onay ekranı görünüyor. Doğrulama tarayıcısını açıp çerezleri kabul edin, pencereyi kapatıp tekrar deneyin."
                )
            if reason.startswith("profile_locked"):
                raise ConflictError(
                    "Tarayıcı profili henüz serbest kalmadı. Açık Chromium pencerelerini kapatıp 2 saniye sonra tekrar deneyin."
                )
            raise ConflictError(
                "Google oturumu hâlâ engelli veya doğrulanamadı. Doğrulama penceresinde arama sonuçlarının açıldığını görüp pencereyi kapatın."
            )
        send_resolved_alert()

        ctx = self._paused_context
        self._paused_context = None
        self._status.paused_for_captcha = False
        self._status.blocked_keyword = None

        if ctx and ctx.get("jobs"):
            rem_jobs: list[dict[str, Any]] = ctx["jobs"]
            rem_steps = sum(len(j["keywords"]) for j in rem_jobs)
            self._stop_requested = False
            self._status.is_scanning = True
            self._status.state = "running"
            self._status.total_steps = rem_steps
            self._status.completed_steps = 0
            self._status.phase_title = f"CAPTCHA aşıldı, {ctx['domain']} devam ediyor..."
            await self.events.broadcast("scan.resumed", {"status": self._status.model_dump()})
            self._task = asyncio.create_task(self._execute_jobs(**ctx))
            return {
                "success": True,
                "resumed": True,
                "message": f"CAPTCHA çözüldü! Kalan {rem_steps} adım taranıyor.",
            }
        return {
            "success": True,
            "resumed": False,
            "message": "Google oturumu sağlıklı olarak işaretlendi.",
        }

    async def _execute_jobs(
        self,
        *,
        domain: str,
        jobs: list[dict[str, Any]],
        all_keywords: list[str],
        location: str,
        language: str,
        search_type: str,
        limit: int,
    ) -> dict[str, Any]:
        self._status.state = "running"
        self._status.started_at = datetime.now(UTC).isoformat()
        await self.events.broadcast("scan.started", {"status": self._status.model_dump()})

        global_step = 0
        progress_lock = asyncio.Lock()

        # Group jobs by engine so distinct engines run concurrently while devices
        # within the same engine stay sequential (safe for persistent profiles).
        by_engine: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for job in jobs:
            by_engine[str(job["engine"])].append(job)

        active_engines = list(by_engine.keys())
        if len(active_engines) > 1:
            self._status.phase_title = (
                f"Paralel tarama: {', '.join(e.capitalize() for e in active_engines)} "
                f"[{search_type.upper()}]"
            )
            await self.events.broadcast("scan.phase", {"status": self._status.model_dump()})

        paused_jobs: list[dict[str, Any]] = []
        blocked_kw: str | None = None

        async def _run_engine_queue(eng_name: str, eng_jobs: list[dict[str, Any]]) -> None:
            nonlocal global_step, blocked_kw
            engine = get_engine(eng_name)
            # Share Serper.dev results across desktop & mobile within the same scan
            # because Serper.dev /search is device-agnostic (avoids burning 2x credits).
            serper_cache: dict[tuple[str, str, str, str, int], KeywordRankResult] | None = (
                {} if eng_name == "google" else None
            )

            for job_idx, job in enumerate(eng_jobs):
                if self._stop_requested:
                    break
                dev = str(job["device"])
                job_kws = list(job["keywords"])
                dev_label = "Mobil" if dev == "mobile" else "Masaüstü"

                async with progress_lock:
                    self._status.current_engine = eng_name
                    self._status.current_device = dev
                    if len(active_engines) == 1:
                        self._status.phase_title = (
                            f"{engine.display_name} ({dev_label}) [{search_type.upper()}]"
                        )
                    await self.events.broadcast("scan.phase", {"status": self._status.model_dump()})

                runner = EngineScanRunner(
                    db=self.db,
                    engine=engine,
                    domain=domain,
                    keywords=job_kws,
                    device=dev,
                    location=location,
                    language=language,
                    max_rank=limit,
                    delay_seconds=DEFAULT_DELAY_SECONDS,
                    search_type=search_type,
                    serper_cache=serper_cache,
                )

                run_id_box: dict[str, int | None] = {"id": None}
                persisted_kws: set[str] = set()
                job_save_lock = asyncio.Lock()

                async def _on_start(
                    _idx: int,
                    _total: int,
                    kw: str,
                    _eng: str = eng_name,
                    _dev: str = dev,
                ) -> None:
                    async with progress_lock:
                        self._status.current_keyword = kw
                        self._status.current_engine = _eng
                        self._status.current_device = _dev
                        exists = any(
                            t.keyword.lower() == kw.lower()
                            and t.engine == _eng
                            and t.device == _dev
                            for t in self._status.active_targets
                        )
                        if not exists:
                            self._status.active_targets.append(
                                ActiveScanTarget(keyword=kw, engine=_eng, device=_dev)
                            )
                        snapshot = self._status.model_dump()
                    await self.events.broadcast("scan.active", {"status": snapshot})

                runner.on_start = _on_start

                async def _on_progress(
                    _idx: int,
                    _total: int,
                    kw: str,
                    res: Any,
                    _eng: str = eng_name,
                    _dev: str = dev,
                    _save_lock: asyncio.Lock = job_save_lock,
                    _run_box: dict[str, int | None] = run_id_box,
                    _persisted: set[str] = persisted_kws,
                ) -> None:
                    nonlocal global_step
                    is_captcha_entry = bool(res.title and "⛔ Google CAPTCHA" in res.title)
                    if not is_captcha_entry:
                        async with _save_lock:
                            async with self.db.session_factory() as session:
                                if _run_box["id"] is None:
                                    _run_box["id"] = await rankings_service.create_scan_run(
                                        session,
                                        domain=domain,
                                        engine=_eng,
                                        device=_dev,
                                        search_type=search_type,
                                        location=location,
                                        language=language,
                                        max_rank=limit,
                                    )
                                await rankings_service.record_single_ranking(
                                    session,
                                    run_id=_run_box["id"],
                                    domain=domain,
                                    engine=_eng,
                                    device=_dev,
                                    search_type=search_type,
                                    max_rank=limit,
                                    result=res,
                                )
                            _persisted.add(kw.lower())

                    async with progress_lock:
                        global_step += 1
                        self._status.completed_steps = global_step
                        self._status.current_keyword = kw
                        self._status.active_targets = [
                            t
                            for t in self._status.active_targets
                            if not (
                                t.keyword.lower() == kw.lower()
                                and t.engine == _eng
                                and t.device == _dev
                            )
                        ]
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
                        snapshot = self._status.model_dump()
                    await self.events.broadcast(
                        "scan.progress",
                        {"entry": entry.model_dump(), "status": snapshot},
                    )

                results = await runner.run(
                    on_progress=_on_progress, should_stop=lambda: self._stop_requested
                )

                # Clear any leftover active targets for this finished engine/device
                async with progress_lock:
                    self._status.active_targets = [
                        t
                        for t in self._status.active_targets
                        if not (t.engine == eng_name and t.device == dev)
                    ]

                if runner.captcha_blocked:
                    clean_res = [
                        r for r in results if not (r.title and "⛔ Google CAPTCHA" in r.title)
                    ]
                    unpersisted = [r for r in clean_res if r.keyword.lower() not in persisted_kws]
                    if unpersisted:
                        async with self.db.session_factory() as session:
                            if run_id_box["id"] is None:
                                await rankings_service.record_scan_results(
                                    session,
                                    domain=domain,
                                    engine=eng_name,
                                    device=dev,
                                    search_type=search_type,
                                    location=location,
                                    language=language,
                                    max_rank=limit,
                                    results=unpersisted,
                                )
                            else:
                                for r in unpersisted:
                                    await rankings_service.record_single_ranking(
                                        session,
                                        run_id=run_id_box["id"],
                                        domain=domain,
                                        engine=eng_name,
                                        device=dev,
                                        search_type=search_type,
                                        max_rank=limit,
                                        result=r,
                                    )
                    done_kws_low = {r.keyword.lower() for r in clean_res}
                    rem_kws = [k for k in job_kws if k.lower() not in done_kws_low] or [
                        runner.blocked_keyword or job_kws[0]
                    ]
                    async with progress_lock:
                        blocked_kw = runner.blocked_keyword or rem_kws[0]
                        paused_jobs.append(
                            {"engine": eng_name, "device": dev, "keywords": rem_kws}
                        )
                        for tail in eng_jobs[job_idx + 1 :]:
                            paused_jobs.append(
                                {
                                    "engine": str(tail["engine"]),
                                    "device": str(tail["device"]),
                                    "keywords": list(tail["keywords"]),
                                }
                            )
                    break

                unpersisted = [r for r in results if r.keyword.lower() not in persisted_kws]
                if unpersisted:
                    async with self.db.session_factory() as session:
                        if run_id_box["id"] is None:
                            await rankings_service.record_scan_results(
                                session,
                                domain=domain,
                                engine=eng_name,
                                device=dev,
                                search_type=search_type,
                                location=location,
                                language=language,
                                max_rank=limit,
                                results=unpersisted,
                            )
                        else:
                            for r in unpersisted:
                                await rankings_service.record_single_ranking(
                                    session,
                                    run_id=run_id_box["id"],
                                    domain=domain,
                                    engine=eng_name,
                                    device=dev,
                                    search_type=search_type,
                                    max_rank=limit,
                                    result=r,
                                )

        try:
            await asyncio.gather(
                *[_run_engine_queue(eng, eng_jobs) for eng, eng_jobs in by_engine.items()]
            )

            if paused_jobs and not self._stop_requested:
                self._paused_context = {
                    "domain": domain,
                    "jobs": paused_jobs,
                    "all_keywords": all_keywords,
                    "location": location,
                    "language": language,
                    "search_type": search_type,
                    "limit": limit,
                }
                self._status.state = "paused_captcha"
                self._status.is_scanning = False
                self._status.paused_for_captcha = True
                self._status.blocked_keyword = blocked_kw
                self._status.phase_title = f"CAPTCHA Engeli: '{blocked_kw}'"
                await self.events.broadcast(
                    "scan.captcha_paused", {"status": self._status.model_dump()}
                )
                return {"outcome": "needs_verification", "error": "CAPTCHA doğrulaması gerekli"}

            # Merge scanned keywords into active pool
            async with self.db.session_factory() as session:
                pool = await keyword_service.get_keyword_pool(session, domain)
                merged = list(pool.keywords)
                seen = {k.lower() for k in merged}
                for kw in all_keywords:
                    if kw.lower() not in seen:
                        merged.append(kw)
                        seen.add(kw.lower())
                await keyword_service.save_keyword_pool(session, domain, keywords=merged)

            outcome = "stopped" if self._stop_requested else "completed"
            self._status.state = "idle"
            self._status.is_scanning = False
            self._status.phase_title = (
                "Tarama tamamlandı" if outcome == "completed" else "Tarama durduruldu"
            )
            await self.events.broadcast(
                "scan.completed",
                {"domain": domain, "outcome": outcome, "status": self._status.model_dump()},
            )
            return {"outcome": outcome}
        except Exception as exc:
            self._status.state = "idle"
            self._status.is_scanning = False
            self._status.phase_title = f"Hata: {exc}"
            await self.events.broadcast(
                "scan.error", {"error": str(exc), "status": self._status.model_dump()}
            )
            return {"outcome": "failed", "error": str(exc)}
        finally:
            self._status.active_targets = []
            if not self._status.paused_for_captcha:
                self._status.is_scanning = False
                self._status.state = "idle"
                self._stop_requested = False
