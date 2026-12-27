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
from ...adapters.browser.runtime import SEO, ensure_cdp_chrome, is_server_mode
from ...adapters.engines.base import BaseEngine, KeywordRankResult, SearchResultItem
from ...core.config import DEFAULT_DELAY_SECONDS, DEFAULT_MAX_RESULTS, DEVICE_PROFILES, LANGUAGES
from ...core.database import DatabaseManager
from ..vault import service as vault_service

ProgressCallback = Callable[[int, int, str, KeywordRankResult], Awaitable[None]]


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

    def _create_browser_config(self) -> BrowserConfig:
        viewport = self.device_config["viewport"]
        headers: dict[str, str] = {
            "Accept-Language": self.lang_config["accept_language"],
            "Sec-Ch-Ua-Mobile": "?1" if self.device_config["is_mobile"] else "?0",
        }
        if self.engine.name == "bing":
            mkt = f"_EDGE_S=mkt={self.location}-tr;" if self.location == "tr" else f"_EDGE_S=mkt={self.location}-{self.location};"
            headers["Cookie"] = f"SRCHHPGUSR=ADLT=OFF&NRSLT=30; {mkt}"

        if self.engine.name == "google" and is_server_mode():
            if ensure_cdp_chrome():
                return BrowserConfig(cdp_url=SEO.url or "http://127.0.0.1:9223", headers=headers, text_mode=False)
            raise RuntimeError("SEO CDP tarayıcısı kullanılamıyor.")

        if self.engine.name == "google":
            os.makedirs(SEO.profile, exist_ok=True)
        use_persistent = self.engine.name == "google" and os.path.exists(SEO.profile)
        cfg_kwargs: dict[str, Any] = {
            "headless": True,
            "use_persistent_context": use_persistent,
            "user_agent": self.device_config["user_agent"],
            "viewport_width": viewport["width"],
            "viewport_height": viewport["height"],
            "headers": headers,
            "extra_args": ["--no-sandbox", "--disable-dev-shm-usage"],
            "text_mode": False,
        }
        if use_persistent:
            cfg_kwargs["user_data_dir"] = str(SEO.profile)
        return BrowserConfig(**cfg_kwargs)

    def _is_google_captcha(self, html_content: str, status_code: int) -> bool:
        low = (html_content or "").lower()
        blocked_text = any(
            s in low
            for s in (
                "sistemlerimiz alışılmadık bir trafik algıladı",
                "our systems have detected unusual traffic",
                "to continue, please type the characters below",
                "robot olmadığını kanıtla",
                "recaptcha__tr.js",
            )
        )
        sorry = len(html_content) < 30000 and any(
            s in low for s in ("solvesimplechallenge", '<form action="index"', "recaptcha")
        )
        return blocked_text or sorry or status_code in (403, 429) or "robot.png" in low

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
                elif status in (403, 429):
                    await vault_service.increment_google_key_usage(
                        session, key_row.id, count=key_row.daily_limit, error_msg="Günlük kota aşıldı"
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
        delay_sec = 3.5 if self.engine.name == "yandex" else 1.5
        run_config = CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            verbose=False,
            delay_before_return_html=delay_sec,
            magic=True,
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

            if (
                self.engine.name == "google"
                and page_num == 1
                and crawl_result.success
                and len(html_content) < 25000
                and not self._is_google_captcha(html_content, status_code)
            ):
                await asyncio.sleep(2.0)
                crawl_result = await crawler.arun(url=url, config=run_config)
                html_content = crawl_result.html or ""
                status_code = getattr(crawl_result, "status_code", 200) or 200

            if self.engine.name == "google" and self._is_google_captcha(html_content, status_code):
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
                await asyncio.sleep(random.uniform(1.5, 2.5))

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
            if not await checker.is_healthy():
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

        results: list[KeywordRankResult] = []
        total = len(self.keywords)
        crawler_cm: AsyncWebCrawler | None = None
        crawler: AsyncWebCrawler | None = None

        async def _get_crawler() -> AsyncWebCrawler:
            nonlocal crawler_cm, crawler
            if crawler is None:
                cfg = await asyncio.to_thread(self._create_browser_config)
                crawler_cm = AsyncWebCrawler(config=cfg)
                crawler = await crawler_cm.__aenter__()
            return crawler

        with SEO.job():
            try:
                for idx, kw in enumerate(self.keywords, 1):
                    if should_stop and should_stop():
                        break
                    try:
                        api_res = await self._try_google_api_pool(kw)
                        res = api_res if api_res is not None else await self._scan_keyword_browser(await _get_crawler(), kw)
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
                    if idx < total:
                        delay = (
                            max(self.delay_seconds, 3.5) + random.uniform(1.0, 3.0)
                            if self.engine.name == "google"
                            else self.delay_seconds + random.uniform(0.5, 1.5)
                        )
                        await asyncio.sleep(delay)
            finally:
                if crawler_cm is not None:
                    with contextlib.suppress(Exception):
                        await crawler_cm.__aexit__(None, None, None)
        return results
