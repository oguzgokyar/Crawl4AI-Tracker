"""
SEO Rank Tracker - Crawl4AI Tarayıcı ve Canlı Takip Yürütücüsü
"""

import asyncio
import threading
import os
import random
from typing import List, Optional, Callable, Dict, Any

from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode

from .config import DEVICE_PROFILES, LOCATIONS, LANGUAGES, DEFAULT_DELAY_SECONDS, DEFAULT_MAX_RESULTS
from .engines import BaseEngine, KeywordRankResult

from .browser_runtime import SEO as _SEO_RUNTIME

# Google CAPTCHA çözümü için persistent Chrome profil dizini
# Sunucu modu: /opt/data/chrome_profile_seo (paylaşılan). Gömülü mod: <SEO_DATA_DIR>/chrome_profile_seo
CHROME_PROFILE_SEO = _SEO_RUNTIME.profile
# PLAYWRIGHT_BROWSERS_PATH: browser_runtime.configure_playwright_browsers() import sırasında ayarlar
# (sunucuda ortak /opt/data/browsers, diğer kurulumlarda Playwright varsayılanı).

class SeoRankTracker:
    def __init__(
        self,
        engine: BaseEngine,
        domain: str,
        keywords: List[str],
        device: str = "desktop",
        location: str = "tr",
        language: str = "tr",
        max_rank: int = DEFAULT_MAX_RESULTS,
        delay_seconds: float = DEFAULT_DELAY_SECONDS,
        search_type: str = "web"
    ):
        self.engine = engine
        self.domain = domain
        self.keywords = [k.strip() for k in keywords if k.strip()]
        self.device = device.lower()
        self.location = location.lower()
        self.language = language.lower()
        self.max_rank = max_rank
        self.delay_seconds = delay_seconds
        self.search_type = search_type.lower()

        # Donanım ve başlık ayarlarını yükle
        self.device_config = DEVICE_PROFILES.get(self.device, DEVICE_PROFILES["desktop"])
        self.lang_config = LANGUAGES.get(self.language, LANGUAGES["tr"])

    def _create_browser_config(self) -> BrowserConfig:
        viewport = self.device_config["viewport"]
        mkt_cookie = f"_EDGE_S=mkt={self.location}-tr;" if self.location == "tr" else f"_EDGE_S=mkt={self.location}-{self.location};"
        headers = {
            "Accept-Language": self.lang_config["accept_language"],
            "Sec-Ch-Ua-Mobile": "?1" if self.device_config["is_mobile"] else "?0",
            "Cookie": f"SRCHHPGUSR=ADLT=OFF&NRSLT=30; {mkt_cookie}"
        }

        # Sunucu yurt dışında (Frankfurt vb.) olduğu için Türkiye hedeflendiğinde yerel IP başlıklarını ekle
        if self.location == "tr":
            headers["X-Forwarded-For"] = "176.240.128.1"
            headers["Client-IP"] = "176.240.128.1"
            headers["X-Real-IP"] = "176.240.128.1"

        # Google için persistent profil cookie'lerini inject et
        if self.engine.name == "google":
            try:
                from .cookie_reader import get_google_cookie_header
                cookie_header = get_google_cookie_header()
                if cookie_header:
                    headers["Cookie"] = cookie_header
            except Exception as e:
                print(f"[Tracker] Cookie okuma hatası: {e}")

        # Google: noVNC masaüstü Chromium servisine (:9223) CDP ile bağlan (yalnızca sunucu modu)
        from .browser_runtime import is_server_mode
        if self.engine.name == "google" and is_server_mode():
            from .cdp_browser import ensure_cdp_chrome
            if ensure_cdp_chrome():
                return BrowserConfig(
                    cdp_url="http://127.0.0.1:9223",
                    headers=headers,
                    text_mode=False
                )
            raise RuntimeError("SEO CDP unavailable; refusing a second browser on persistent profile")

        # Diğer motorlar veya gömülü mod: Crawl4AI'nin kendi Playwright Chromium'u
        if self.engine.name == "google":
            os.makedirs(CHROME_PROFILE_SEO, exist_ok=True)
        use_persistent = (
            self.engine.name == "google" and
            os.path.exists(CHROME_PROFILE_SEO)
        )

        return BrowserConfig(
            headless=True,
            use_persistent_context=use_persistent,
            user_data_dir=CHROME_PROFILE_SEO if use_persistent else None,
            user_agent=self.device_config["user_agent"],
            viewport_width=viewport["width"],
            viewport_height=viewport["height"],
            headers=headers,
            extra_args=["--no-sandbox", "--disable-dev-shm-usage"],
            text_mode=False
        )

    async def scan_single_keyword(
        self,
        crawler: AsyncWebCrawler,
        keyword: str
    ) -> KeywordRankResult:
        search_url = self.engine.build_search_url(
            keyword=keyword,
            location=self.location,
            language=self.language,
            num_results=self.max_rank,
            search_type=self.search_type
        )

        # Yandex JavaScript ile sonuçları yüklediği için en az 3.5 sn render beklemesi gerekir
        delay_sec = 3.5 if self.engine.name == "yandex" else 1.0

        run_config = CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            verbose=False,
            delay_before_return_html=delay_sec,
            magic=True
        )

        crawl_result = await crawler.arun(url=search_url, config=run_config)
        html_content = crawl_result.html or ""
        status_code = getattr(crawl_result, "status_code", 200) or 200

        # YALNIZCA GERÇEK CAPTCHA BULMACASI ÇIKTIYSA DURAKLAT VE BİLDİR
        if self.engine.name == "google":
            # Google normal sonuç sayfalarında da dahili JS içinde "/sorry/index" geçebilir.
            # Gerçek bir engellemede sayfa boyutu küçüktür (< 30KB) ve doğrudan sorry URL'ine yönlenir ya da bilinen bot blokaj metinlerini içerir.
            html_lower = html_content.lower()
            is_blocked_text = (
                "sistemlerimiz alışılmadık bir trafik algıladı" in html_lower or
                "our systems have detected unusual traffic" in html_lower or
                "to continue, please type the characters below" in html_lower or
                "robot olmadığını kanıtla" in html_lower or
                "recaptcha__tr.js" in html_lower
            )
            is_sorry_page = (
                len(html_content) < 30000 and (
                    "solvesimplechallenge" in html_lower or
                    "<form action=\"index\"" in html_lower or
                    "recaptcha" in html_lower
                )
            )
            is_real_captcha = is_blocked_text or is_sorry_page or status_code in (403, 429) or "robot.png" in html_lower
            if is_real_captcha:
                from .google_session import GoogleSessionChecker
                from .captcha_notifier import send_captcha_alert
                import subprocess
                GoogleSessionChecker().mark_blocked(f"captcha_during_scan:{keyword}")
                send_captcha_alert(keyword=keyword, engine="Google")
                # Fail fast; user explicitly opens the isolated manual session.
                self.captcha_blocked = True
                self.blocked_keyword = keyword
                return KeywordRankResult(
                    keyword=keyword,
                    engine=self.engine.name,
                    found=False,
                    rank=None,
                    url=None,
                    title="⛔ Google CAPTCHA engeli — noVNC ile çözün",
                    top_competitors=[],
                    total_results_checked=0,
                    search_type=self.search_type
                )

        if not crawl_result.success:
            # Hata durumunda boş sonuç dön
            return KeywordRankResult(
                keyword=keyword,
                engine=self.engine.name,
                found=False,
                rank=None,
                url=None,
                title=None,
                top_competitors=[],
                total_results_checked=0,
                search_type=self.search_type
            )

        parsed_results = self.engine.parse_results(html_content, crawl_result, search_type=self.search_type)

        # Sonuçlar yabancı/boş veya şüpheli ise fallback mekanizmasına geç
        if hasattr(self.engine, "fetch_fallback_results") and self.search_type == "web":
            # Eğer hiç sonuç çıkmadıysa ya da Bing/Google alakasız yabancı indeks döndüyse
            needs_fallback = False
            if not parsed_results:
                needs_fallback = True
            elif self.engine.name == "bing":
                # Alakasız genel sorgu saptırması (Kosova, Starbucks, Démineur, Çince vb.)
                # veya aranan Türkçe sektör kelimesi (pergola, tente, cam, balkon vb.) sonuçlarda hiç yoksa
                kw_tokens = [w.lower() for w in keyword.split() if len(w) > 3]
                found_kw = False
                for r in parsed_results:
                    t_str = (r.title + " " + r.url).lower()
                    if any(t in t_str for t in kw_tokens):
                        found_kw = True
                        break
                if not found_kw:
                    needs_fallback = True

            if needs_fallback:
                fb = self.engine.fetch_fallback_results(
                    keyword=keyword,
                    max_results=self.max_rank,
                    location=self.location
                )
                if fb:
                    parsed_results = fb

        return self.engine.evaluate_target_domain(
            keyword=keyword,
            target_domain=self.domain,
            results=parsed_results,
            max_rank=self.max_rank,
            search_type=self.search_type,
            html=html_content
        )

    async def run_scan(self, on_progress=None, should_stop=None, job_id=None, on_acquired=None):
        import uuid
        from .browser_runtime import SEO, get_heavy_job
        cancel_event = threading.Event()
        coord_url = (os.environ.get("HEAVY_JOB_COORDINATOR_URL") or "").rstrip("/")
        coord_token = os.environ.get("HEAVY_JOB_COORDINATOR_TOKEN") or ""
        claim = None
        heavy_job = get_heavy_job() if (coord_url and coord_token) else None
        if heavy_job:
            claim = heavy_job(job_id or os.environ.get('HEAVY_JOB_ID') or 'seo:' + str(uuid.uuid4()), claim_id='seo-browser:' + str(uuid.uuid4()), cancel_event=cancel_event)
        entered = False
        try:
            if claim:
                acquiring = asyncio.create_task(asyncio.to_thread(claim.__enter__))
                try:
                    await asyncio.shield(acquiring)
                except asyncio.CancelledError:
                    cancel_event.set()
                    async def finish_acquisition():
                        try:
                            await acquiring
                        except (Exception, asyncio.CancelledError):
                            # Failed/cancelled __enter__ already releases its ticket.
                            return
                        await asyncio.to_thread(claim.__exit__, None, None, None)
                    cleanup = asyncio.create_task(finish_acquisition())
                    while not cleanup.done():
                        try:
                            await asyncio.shield(cleanup)
                        except asyncio.CancelledError:
                            continue
                    cleanup.result()
                    raise
                entered = True
            else:
                entered = True
            if should_stop and should_stop():
                return []
            if on_acquired:
                res = on_acquired()
                if asyncio.iscoroutine(res):
                    await res
            with SEO.job():
                return await self._run_scan(on_progress, should_stop)
        except asyncio.CancelledError:
            cancel_event.set()
            raise
        finally:
            if entered:
                async def finish_job():
                    try:
                        if not getattr(self, "captcha_blocked", False):
                            if not await asyncio.to_thread(SEO.stop, idle_seconds=0):
                                await asyncio.to_thread(SEO.schedule_idle_cleanup, 900)
                        else:
                            await asyncio.to_thread(SEO.schedule_idle_cleanup, 900)
                    finally:
                        if claim:
                            await asyncio.to_thread(claim.__exit__, None, None, None)
                cleanup = asyncio.create_task(finish_job())
                cancelled = False
                while not cleanup.done():
                    try:
                        await asyncio.shield(cleanup)
                    except asyncio.CancelledError:
                        cancel_event.set()
                        cancelled = True
                cleanup.result()
                if cancelled:
                    raise asyncio.CancelledError

    async def _run_scan(
        self,
        on_progress: Optional[Callable[[int, int, str, KeywordRankResult], None]] = None,
        should_stop: Optional[Callable[[], bool]] = None
    ) -> List[KeywordRankResult]:
        """Tüm anahtar kelimeleri sırayla tarar ve canlı geri bildirim sağlar. should_stop True dönerse güvenle sonlanır."""

        # ── Google oturum kontrolü (sunucu modu: paylaşılan CDP tarayıcısı) ──
        # Gömülü modda CDP/noVNC yok; CAPTCHA tarama sırasında sayfadan algılanır.
        from .browser_runtime import is_server_mode
        if self.engine.name == "google" and is_server_mode():
            from .google_session import GoogleSessionChecker
            from .captcha_notifier import send_captcha_alert
            import subprocess
            checker = GoogleSessionChecker()
            healthy = await checker.is_healthy()
            if not healthy:
                first_kw = self.keywords[0] if self.keywords else "Google"
                print(f"[Tracker] ⚠️ Google CAPTCHA engeli! Tarama durduruluyor, noVNC açılıyor: '{first_kw}'")
                send_captcha_alert(keyword=f"{first_kw} (tarama başlangıcı)", engine="Google")
                self.captcha_blocked = True
                self.blocked_keyword = first_kw
                blocked_results = []
                for kw in self.keywords:
                    blocked_results.append(KeywordRankResult(
                        keyword=kw,
                        engine=self.engine.name,
                        found=False,
                        rank=None,
                        url=None,
                        title="⛔ Google CAPTCHA engeli — noVNC ile çözün",
                        top_competitors=[],
                        total_results_checked=0,
                        search_type=self.search_type
                    ))
                return blocked_results
        # ──────────────────────────────────────────────────────────────────

        browser_config = await asyncio.to_thread(self._create_browser_config)
        all_results: List[KeywordRankResult] = []
        total = len(self.keywords)

        async with AsyncWebCrawler(config=browser_config) as crawler:
            for idx, kw in enumerate(self.keywords, 1):
                if should_stop and should_stop():
                    break

                try:
                    result = await self.scan_single_keyword(crawler, kw)
                except Exception as e:
                    # Beklenmeyen bir istisna durumunda akışı kırmadan hata kaydet
                    result = KeywordRankResult(
                        keyword=kw,
                        engine=self.engine.name,
                        found=False,
                        rank=None,
                        url=None,
                        title=f"Hata: {str(e)}",
                        top_competitors=[],
                        total_results_checked=0,
                        search_type=self.search_type
                    )

                all_results.append(result)

                if on_progress:
                    on_progress(idx, total, kw, result)

                # CAPTCHA engeli tespit edildiyse kalan kelimeleri taramayı durdur
                if getattr(self, "captcha_blocked", False) or (result.title and "⛔ Google CAPTCHA" in result.title):
                    print(f"[Tracker] ⛔ '{kw}' kelimesinde CAPTCHA tespit edildi. Kalan {total - idx} kelime bekletilerek tarama durduruldu.")
                    break

                if should_stop and should_stop():
                    break

                # Son kelime değilse rate limit koruması için bekle
                if idx < total:
                    if self.engine.name == "google":
                        # Google için insan benzeri organik gecikme (4 - 6.5 sn)
                        delay = max(self.delay_seconds, 3.5) + random.uniform(1.0, 3.0)
                    else:
                        delay = self.delay_seconds + random.uniform(0.5, 1.5)
                    await asyncio.sleep(delay)

        return all_results
