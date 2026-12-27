"""Crawl4AI + Playwright single-engine keyword rank runner with Google API Pool fallback."""

from __future__ import annotations

import asyncio
import contextlib
import os
import random
from collections.abc import Awaitable, Callable
from typing import Any

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig

from ...adapters.browser.google_api_pool import search_google_cse_page
from ...adapters.browser.google_session import GoogleSessionChecker
from ...adapters.browser.notifier import send_captcha_alert
from ...adapters.browser.runtime import (
    SEO,
    build_google_browser_spec,
    ensure_cdp_chrome,
    is_captcha_browser_open,
    is_server_mode,
)
from ...adapters.engines.base import BaseEngine, KeywordRankResult, SearchResultItem
from ...core.config import DEFAULT_DELAY_SECONDS, DEFAULT_MAX_RESULTS, DEVICE_PROFILES, LANGUAGES
from ...core.database import DatabaseManager
from ..vault import service as vault_service

ProgressCallback = Callable[[int, int, str, KeywordRankResult], Awaitable[None]]
StartCallback = Callable[[int, int, str], Awaitable[None]]

ENGINE_CONCURRENCY: dict[str, int] = {
    "google": 1,
    "bing": 3,
    "duckduckgo": 3,
    "yandex": 2,
}


class EngineScanRunner:
    """Executes keyword ranking scans for one engine/device combination."""

    def __init__(
        self,
        *,
        db: DatabaseManager,
        engine: BaseEngine,
        domain: str,
        keywords: list[str],
        device: str = "desktop",
        location: str = "tr",
        language: str = "tr",
        max_rank: int = DEFAULT_MAX_RESULTS,
        delay_seconds: float = DEFAULT_DELAY_SECONDS,
        search_type: str = "web",
    ) -> None:
        self.db = db
        self.engine = engine
        self.domain = domain
        self.keywords = [k.strip() for k in keywords if k.strip()]
        self.device = device.lower()
        self.location = location.lower()
        self.language = language.lower()
        self.max_rank = max_rank
        self.delay_seconds = delay_seconds
        self.search_type = search_type.lower()
        self.device_config = DEVICE_PROFILES.get(self.device, DEVICE_PROFILES["desktop"])
        self.lang_config = LANGUAGES.get(self.language, LANGUAGES["tr"])
        self.captcha_blocked = False
        self.blocked_keyword: str | None = None
        self.on_start: StartCallback | None = None

    def _create_browser_config(self) -> BrowserConfig:
        is_web = self.search_type == "web"
        spec = build_google_browser_spec(self.device, self.language)
        viewport = spec["viewport"]
        headers: dict[str, str] = {
            "Accept-Language": spec["accept_language"],
            "Sec-Ch-Ua-Mobile": "?1" if spec["is_mobile"] else "?0",
        }
        if self.engine.name == "bing":
            mkt = (
                f"_EDGE_S=mkt={self.location}-tr;"
                if self.location == "tr"
                else f"_EDGE_S=mkt={self.location}-{self.location};"
            )
            headers["Cookie"] = f"SRCHHPGUSR=ADLT=OFF&NRSLT=30; {mkt}"

        if self.engine.name == "google" and is_server_mode():
            if ensure_cdp_chrome():
                return BrowserConfig(
                    cdp_url=SEO.url or "http://127.0.0.1:9223",
                    headers=headers,
                    text_mode=is_web,
                    light_mode=True,
                    verbose=False,
                )
            raise RuntimeError("SEO CDP tarayıcısı kullanılamıyor.")

        if self.engine.name == "google":
            if is_captcha_browser_open():
                raise RuntimeError(
                    "Doğrulama tarayıcısı hâlâ açık. Pencereyi kapatıp tekrar deneyin."
                )
            os.makedirs(SEO.profile, exist_ok=True)
        use_persistent = self.engine.name == "google" and os.path.exists(SEO.profile)
        cfg_kwargs: dict[str, Any] = {
            "headless": True,
            "use_persistent_context": use_persistent,
            "user_agent": spec["user_agent"],
            "viewport_width": viewport["width"],
            "viewport_height": viewport["height"],
            "headers": headers,
            "extra_args": spec["args"],
            "text_mode": is_web,
            "light_mode": True,
            "verbose": False,
        }
        if use_persistent:
            cfg_kwargs["user_data_dir"] = str(SEO.profile)
        return BrowserConfig(**cfg_kwargs)

    def _is_google_captcha(
        self, html_content: str, status_code: int, final_url: str = ""
    ) -> bool:
        url_low = (final_url or "").lower()
        if "/sorry/" in url_low or status_code in (403, 429):
            return True
        low = (html_content or "").lower()
        has_organic_dom = (
            'class="tf2cxc"' in low
            or 'class="yurubf"' in low
            or 'id="rso"' in low
        )
        if has_organic_dom and status_code == 200:
            return False
        blocked_text = any(
            s in low
            for s in (
                "sistemlerimiz alışılmadık bir trafik algıladı",
                "our systems have detected unusual traffic",
                "to continue, please type the characters below",
                "robot olmadığını kanıtla",
                "recaptcha__tr.js",
                "captcha-form",
                "solvesimplechallenge",
            )
        )
        sorry = len(html_content) < 30000 and (
            '<form action="index"' in low or "g-recaptcha" in low
        )
        return blocked_text or sorry or "robot.png" in low

    async def _try_google_api_pool(self, keyword: str) -> KeywordRankResult | None:
        if self.engine.name != "google" or self.search_type != "web":
            return None
        if os.environ.get("SEO_DISABLE_GOOGLE_API_POOL") == "1":
            return None

        max_to_fetch = min(self.max_rank, 30)
        items: list[SearchResultItem] = []
        seen_domains: set[str] = set()

        async with self.db.session_factory() as session:
            if await vault_service.get_next_available_google_key(session) is None:
                return None

            for start_idx in range(1, max_to_fetch + 1, 10):
                key_row = await vault_service.get_next_available_google_key(session)
                if key_row is None:
                    break
                status, page_items, err = await search_google_cse_page(
                    api_key=key_row.api_key,
                    cx=key_row.cx,
                    keyword=keyword,
                    location=self.location,
                    language=self.language,
                    start_idx=start_idx,
                    num=min(10, max_to_fetch - start_idx + 1),
                )
                if status == 200:
                    await vault_service.increment_google_key_usage(session, key_row.id, count=1)
                    if not page_items:
                        break
                    for it in page_items:
                        if it.domain not in seen_domains:
                            seen_domains.add(it.domain)
                            it.rank = len(items) + 1
                            items.append(it)
                    found_target = any(
                        self.engine.domains_match(r.domain, self.domain) for r in items
                    )
                    if (found_target and len(items) >= 5) or len(items) >= max_to_fetch:
                        break
                elif status in (403, 429):
                    await vault_service.increment_google_key_usage(
                        session,
                        key_row.id,
                        count=key_row.daily_limit,
                        error_msg="Günlük kota aşıldı",
                    )
                else:
                    await vault_service.increment_google_key_usage(
                        session, key_row.id, count=0, error_msg=err
                    )
                    break

        if not items:
            return None
        return self.engine.evaluate_target_domain(
            keyword=keyword,
            target_domain=self.domain,
            results=items,
            max_rank=self.max_rank,
            search_type=self.search_type,
        )

    async def _scan_keyword_browser(
        self, crawler: AsyncWebCrawler, keyword: str
    ) -> KeywordRankResult:
        delay_sec = 2.2 if self.engine.name == "yandex" else 1.0
        run_config = CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            verbose=False,
            delay_before_return_html=delay_sec,
            magic=self.engine.name == "google",
        )
        max_pages = 1 if self.search_type != "web" else min(max(1, (self.max_rank + 9) // 10), 4)
        combined: list[SearchResultItem] = []
        seen_domains: set[str] = set()
        first_html = ""

        for page_num in range(1, max_pages + 1):
            url = self.engine.build_search_url(
                keyword=keyword,
                location=self.location,
                language=self.language,
                num_results=self.max_rank,
                search_type=self.search_type,
                page=page_num,
            )
            crawl_result: Any = await crawler.arun(url=url, config=run_config)
            html_content = crawl_result.html or ""
            status_code = getattr(crawl_result, "status_code", 200) or 200
            final_url = str(getattr(crawl_result, "url", "") or "")

            if (
                self.engine.name == "google"
                and page_num == 1
                and crawl_result.success
                and len(html_content) < 25000
                and not self._is_google_captcha(html_content, status_code, final_url)
            ):
                await asyncio.sleep(1.5)
                crawl_result = await crawler.arun(url=url, config=run_config)
                html_content = crawl_result.html or ""
                status_code = getattr(crawl_result, "status_code", 200) or 200
                final_url = str(getattr(crawl_result, "url", "") or "")

            if self.engine.name == "google" and self._is_google_captcha(
                html_content, status_code, final_url
            ):
                GoogleSessionChecker().mark_blocked(f"captcha_during_scan:{keyword}")
                send_captcha_alert(keyword=keyword, engine="Google")
                self.captcha_blocked = True
                self.blocked_keyword = keyword
                msg = (
                    "⛔ Google CAPTCHA engeli — noVNC ile çözün"
                    if is_server_mode()
                    else "⛔ Google CAPTCHA engeli — yerel tarayıcıda doğrulayın veya Google API Havuzu kullanın"
                )
                return KeywordRankResult(
                    keyword=keyword,
                    engine=self.engine.name,
                    found=False,
                    rank=None,
                    url=None,
                    title=msg,
                    top_competitors=[],
                    total_results_checked=0,
                    search_type=self.search_type,
                )

            if not crawl_result.success:
                if page_num == 1:
                    return KeywordRankResult(
                        keyword=keyword,
                        engine=self.engine.name,
                        found=False,
                        rank=None,
                        url=None,
                        title=None,
                        top_competitors=[],
                        total_results_checked=0,
                        search_type=self.search_type,
                    )
                break

            if page_num == 1:
                first_html = html_content

            parsed = self.engine.parse_results(html_content, crawl_result, search_type=self.search_type)
            added = 0
            for item in parsed:
                key = item.domain.lower()
                if key in seen_domains:
                    continue
                seen_domains.add(key)
                item.rank = len(combined) + 1
                combined.append(item)
                added += 1

            found_target = any(self.engine.domains_match(r.domain, self.domain) for r in combined)
            if (found_target and len(combined) >= 5) or len(combined) >= self.max_rank or added == 0:
                break
            if page_num < max_pages:
                pause = random.uniform(1.2, 2.0) if self.engine.name == "google" else random.uniform(0.7, 1.3)
                await asyncio.sleep(pause)

        return self.engine.evaluate_target_domain(
            keyword=keyword,
            target_domain=self.domain,
            results=combined,
            max_rank=self.max_rank,
            search_type=self.search_type,
            html=first_html,
        )

    async def run(
        self,
        *,
        on_progress: ProgressCallback | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> list[KeywordRankResult]:
        if self.engine.name == "google" and is_server_mode():
            checker = GoogleSessionChecker()
            if not await checker.is_healthy(language=self.language):
                first_kw = self.keywords[0] if self.keywords else "Google"
                send_captcha_alert(keyword=first_kw, engine="Google")
                self.captcha_blocked = True
                self.blocked_keyword = first_kw
                return [
                    KeywordRankResult(
                        keyword=kw,
                        engine="google",
                        found=False,
                        rank=None,
                        url=None,
                        title="⛔ Google CAPTCHA engeli — noVNC ile çözün",
                        top_competitors=[],
                        total_results_checked=0,
                        search_type=self.search_type,
                    )
                    for kw in self.keywords
                ]

        total = len(self.keywords)
        crawler_cm: AsyncWebCrawler | None = None
        crawler: AsyncWebCrawler | None = None
        crawler_lock = asyncio.Lock()

        async def _get_crawler() -> AsyncWebCrawler:
            nonlocal crawler_cm, crawler
            async with crawler_lock:
                if crawler is None:
                    cfg = await asyncio.to_thread(self._create_browser_config)
                    crawler_cm = AsyncWebCrawler(config=cfg)
                    crawler = await crawler_cm.__aenter__()
                return crawler

        concurrency = ENGINE_CONCURRENCY.get(self.engine.name, 2)
        results: list[KeywordRankResult] = []

        # Only acquire SEO.job() lock for Google (which uses the shared persistent profile)
        lock_ctx = SEO.job() if self.engine.name == "google" else contextlib.nullcontext()
        with lock_ctx:
            try:
                if concurrency <= 1:
                    for idx, kw in enumerate(self.keywords, 1):
                        if should_stop and should_stop():
                            break
                        if self.on_start:
                            await self.on_start(idx, total, kw)
                        served_via_api = False
                        try:
                            api_res = await self._try_google_api_pool(kw)
                            if api_res is not None:
                                res = api_res
                                served_via_api = True
                            else:
                                res = await self._scan_keyword_browser(await _get_crawler(), kw)
                        except Exception as exc:
                            res = KeywordRankResult(
                                keyword=kw,
                                engine=self.engine.name,
                                found=False,
                                rank=None,
                                url=None,
                                title=f"Hata: {exc}",
                                top_competitors=[],
                                total_results_checked=0,
                                search_type=self.search_type,
                            )
                        results.append(res)
                        if self.captcha_blocked:
                            break
                        if on_progress:
                            await on_progress(idx, total, kw, res)
                        if should_stop and should_stop():
                            break
                        if idx < total and not served_via_api:
                            delay = max(self.delay_seconds, 2.5) + random.uniform(0.8, 2.0)
                            await asyncio.sleep(delay)
                else:
                    sem = asyncio.Semaphore(concurrency)
                    done_count = 0
                    progress_lock = asyncio.Lock()
                    ordered: dict[int, KeywordRankResult] = {}

                    async def _worker(idx: int, kw: str) -> None:
                        nonlocal done_count
                        async with sem:
                            if should_stop and should_stop():
                                return
                            if self.on_start:
                                await self.on_start(idx, total, kw)
                            try:
                                res = await self._scan_keyword_browser(await _get_crawler(), kw)
                            except Exception as exc:
                                res = KeywordRankResult(
                                    keyword=kw,
                                    engine=self.engine.name,
                                    found=False,
                                    rank=None,
                                    url=None,
                                    title=f"Hata: {exc}",
                                    top_competitors=[],
                                    total_results_checked=0,
                                    search_type=self.search_type,
                                )
                            async with progress_lock:
                                ordered[idx] = res
                                done_count += 1
                                cur = done_count
                            if on_progress:
                                await on_progress(cur, total, kw, res)
                            if not (should_stop and should_stop()):
                                await asyncio.sleep(random.uniform(0.5, 1.1))

                    await asyncio.gather(*[_worker(i, k) for i, k in enumerate(self.keywords, 1)])
                    results = [ordered[i] for i in sorted(ordered)]
            finally:
                if crawler_cm is not None:
                    with contextlib.suppress(Exception):
                        await crawler_cm.__aexit__(None, None, None)
        return results
