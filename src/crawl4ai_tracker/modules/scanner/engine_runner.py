"""Crawl4AI + Playwright single-engine keyword rank runner with Google API Pool fallback."""

from __future__ import annotations

import asyncio
import contextlib
import os
import random
from collections.abc import Awaitable, Callable
from typing import Any

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig
from sqlalchemy import func, select

from ...adapters.browser.google_session import GoogleSessionChecker
from ...adapters.browser.notifier import send_captcha_alert
from ...adapters.browser.runtime import (
    SEO,
    build_google_browser_spec,
    ensure_cdp_chrome,
    get_active_cdp_url,
    is_captcha_browser_open,
    is_server_mode,
)
from ...adapters.browser.serper_api import extract_serper_features, search_serper_page
from ...adapters.engines.base import BaseEngine, KeywordRankResult, SearchResultItem
from ...core.config import DEFAULT_DELAY_SECONDS, DEFAULT_MAX_RESULTS, DEVICE_PROFILES, LANGUAGES
from ...core.database import DatabaseManager
from ...core.models import Ranking
from ..vault import service as vault_service

ProgressCallback = Callable[[int, int, str, KeywordRankResult], Awaitable[None]]
StartCallback = Callable[[int, int, str], Awaitable[None]]

ENGINE_CONCURRENCY: dict[str, int] = {
    "google": 1,
    "bing": 3,
    "duckduckgo": 3,
    "yandex": 2,
}
SERPER_CONCURRENCY = 5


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
        serper_cache: dict[tuple[str, str, str, str, int], KeywordRankResult] | None = None,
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
        self.serper_cache = serper_cache
        self._prev_ranks: dict[str, int | None] | None = None
        self._pool_lock = asyncio.Lock()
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

        custom_cdp = get_active_cdp_url()
        if custom_cdp:
            return BrowserConfig(
                cdp_url=custom_cdp,
                create_isolated_context=True,
                headers=headers,
                text_mode=is_web,
                light_mode=True,
                verbose=False,
            )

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

    async def _ensure_prev_ranks(self) -> dict[str, int | None]:
        """Load latest Google rank per keyword once so Serper picks 1-credit vs 2-credit depth."""
        if self._prev_ranks is not None:
            return self._prev_ranks
        prev_map: dict[str, int | None] = {}
        try:
            async with self.db.session_factory() as session:
                latest_subq = (
                    select(
                        Ranking.keyword,
                        func.max(Ranking.id).label("max_id"),
                    )
                    .where(
                        Ranking.domain == self.domain,
                        Ranking.engine == self.engine.name,
                        Ranking.search_type == self.search_type,
                    )
                    .group_by(Ranking.keyword)
                    .subquery()
                )
                rows = (
                    await session.execute(
                        select(Ranking.keyword, Ranking.rank).join(
                            latest_subq, Ranking.id == latest_subq.c.max_id
                        )
                    )
                ).all()
                for kw, rank in rows:
                    prev_map[str(kw).strip().lower()] = int(rank) if rank is not None else None
        except Exception:
            prev_map = {}
        self._prev_ranks = prev_map
        return prev_map

    def _serper_cache_key(self, keyword: str) -> tuple[str, str, str, str, int]:
        return (
            keyword.strip().lower(),
            self.location,
            self.language,
            self.search_type,
            self.max_rank,
        )

    async def _serper_fetch_one_page(
        self,
        *,
        keyword: str,
        page_num: int,
        num: int,
        env_key: str,
    ) -> tuple[bool, list[SearchResultItem], dict[str, Any]]:
        """Execute one Serper.dev page call with automatic key rotation on credit exhaustion."""
        for _attempt in range(5):
            async with self._pool_lock, self.db.session_factory() as session:
                key_row = await vault_service.get_next_available_google_key(session)
                key_id = key_row.id if key_row is not None else None
                key_remaining = (
                    max(1, key_row.daily_limit - key_row.usage_today)
                    if key_row is not None
                    else 0
                )
                active_key = key_row.api_key if key_row is not None else env_key

            if not active_key:
                return False, [], {}

            status, page_items, raw_data, credits_used, err = await search_serper_page(
                api_key=active_key,
                keyword=keyword,
                location=self.location,
                language=self.language,
                search_type=self.search_type,
                page=page_num,
                num=num,
            )

            if status == 200:
                if key_id is not None:
                    async with self._pool_lock, self.db.session_factory() as session:
                        await vault_service.increment_google_key_usage(
                            session, key_id, count=credits_used, error_msg=None
                        )
                return True, page_items, raw_data

            if status in (400, 402, 403, 429):
                if key_id is not None:
                    async with self._pool_lock, self.db.session_factory() as session:
                        await vault_service.increment_google_key_usage(
                            session,
                            key_id,
                            count=key_remaining,
                            error_msg=err or "Serper.dev kredi/kota tükendi",
                        )
                    continue
                return False, [], {}

            if key_id is not None:
                async with self._pool_lock, self.db.session_factory() as session:
                    await vault_service.increment_google_key_usage(
                        session, key_id, count=0, error_msg=err
                    )
            return False, [], {}

        return False, [], {}

    async def _try_serper_pool(self, keyword: str) -> KeywordRankResult | None:
        cache_key = self._serper_cache_key(keyword)
        if self.serper_cache is not None and cache_key in self.serper_cache:
            cached = self.serper_cache[cache_key]
            return KeywordRankResult(
                keyword=keyword,
                engine=cached.engine,
                found=cached.found,
                rank=cached.rank,
                url=cached.url,
                title=cached.title,
                top_competitors=list(cached.top_competitors),
                total_results_checked=cached.total_results_checked,
                search_type=cached.search_type,
                serp_features=cached.serp_features,
            )

        max_to_fetch = min(self.max_rank, 40)
        env_key = os.environ.get("SERPER_API_KEY", "").strip()

        async with self._pool_lock, self.db.session_factory() as session:
            has_db_key = (await vault_service.get_next_available_google_key(session)) is not None
        if not has_db_key and not env_key:
            return None

        items: list[SearchResultItem] = []
        seen_domains: set[str] = set()
        first_raw: dict[str, Any] = {}

        def _append_items(page_items: list[SearchResultItem]) -> int:
            added = 0
            for it in page_items:
                if it.domain not in seen_domains:
                    seen_domains.add(it.domain)
                    it.rank = len(items) + 1
                    items.append(it)
                    added += 1
            return added

        if self.search_type != "web":
            ok, page_items, raw_data = await self._serper_fetch_one_page(
                keyword=keyword,
                page_num=1,
                num=min(max_to_fetch, 20),
                env_key=env_key,
            )
            if ok:
                first_raw = raw_data
                _append_items(page_items)
        else:
            prev_ranks = await self._ensure_prev_ranks()
            prev_rank = prev_ranks.get(keyword.strip().lower())
            # Smart credit depth:
            # - Top-10 keywords or limit<=10: num=10 (1 credit); only paginate if dropped out of Top 10
            # - Unranked or rank>10 with limit>10: single call num=min(max_to_fetch, 30) (2 credits vs 3 pages)
            use_deep_first = max_to_fetch > 10 and (prev_rank is None or prev_rank > 10)
            first_num = min(max_to_fetch, 30) if use_deep_first else min(max_to_fetch, 10)

            ok, page_items, raw_data = await self._serper_fetch_one_page(
                keyword=keyword,
                page_num=1,
                num=first_num,
                env_key=env_key,
            )
            if ok and page_items:
                first_raw = raw_data
                _append_items(page_items)
                found_target = any(
                    self.engine.domains_match(r.domain, self.domain) for r in items
                )
                # If deep single-shot returned >=15 items (honored num=30) we're done in 1 call (2 credits).
                # Otherwise paginate remaining pages of 10 if target not yet found.
                needs_more_pages = (
                    not (found_target and len(items) >= 5)
                    and len(items) < max_to_fetch
                    and not (use_deep_first and len(page_items) >= 15)
                )
                if needs_more_pages:
                    max_pages = min(max(1, (max_to_fetch + 9) // 10), 4)
                    for page_num in range(2, max_pages + 1):
                        ok_next, next_items, _ = await self._serper_fetch_one_page(
                            keyword=keyword,
                            page_num=page_num,
                            num=10,
                            env_key=env_key,
                        )
                        if not ok_next or not next_items:
                            break
                        _append_items(next_items)
                        found_target = any(
                            self.engine.domains_match(r.domain, self.domain) for r in items
                        )
                        if (found_target and len(items) >= 5) or len(items) >= max_to_fetch:
                            break

        if not items:
            return None
        result = self.engine.evaluate_target_domain(
            keyword=keyword,
            target_domain=self.domain,
            results=items,
            max_rank=self.max_rank,
            search_type=self.search_type,
        )
        if self.search_type == "web" and first_raw:
            result.serp_features = extract_serper_features(first_raw, self.domain)
        if self.serper_cache is not None:
            self.serper_cache[cache_key] = result
        return result

    async def _try_google_api_pool(self, keyword: str) -> KeywordRankResult | None:
        if self.engine.name != "google":
            return None
        if os.environ.get("SEO_DISABLE_GOOGLE_API_POOL") == "1":
            return None
        return await self._try_serper_pool(keyword)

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
                    else "⛔ Google CAPTCHA engeli — yerel tarayıcıda doğrulayın veya Serper.dev API Havuzu kullanın"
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

    async def _has_api_pool_available(self) -> bool:
        if self.engine.name != "google" or os.environ.get("SEO_DISABLE_GOOGLE_API_POOL") == "1":
            return False
        if os.environ.get("SERPER_API_KEY", "").strip():
            return True
        async with self.db.session_factory() as session:
            return (await vault_service.get_next_available_google_key(session)) is not None

    async def _run_serper_concurrent(
        self,
        *,
        on_progress: ProgressCallback | None,
        should_stop: Callable[[], bool] | None,
    ) -> tuple[dict[int, KeywordRankResult], list[tuple[int, str]]]:
        """Run Google keywords concurrently via Serper.dev; return (served_by_idx, fallback_list)."""
        total = len(self.keywords)
        await self._ensure_prev_ranks()
        sem = asyncio.Semaphore(SERPER_CONCURRENCY)
        done_lock = asyncio.Lock()
        done_count = 0
        served: dict[int, KeywordRankResult] = {}
        fallback: list[tuple[int, str]] = []

        async def _worker(idx: int, kw: str) -> None:
            nonlocal done_count
            async with sem:
                if should_stop and should_stop():
                    return
                if self.on_start:
                    await self.on_start(idx, total, kw)
                res = await self._try_google_api_pool(kw)
                if res is None:
                    async with done_lock:
                        fallback.append((idx, kw))
                    return
                async with done_lock:
                    served[idx] = res
                    done_count += 1
                    cur = done_count
                if on_progress:
                    await on_progress(cur, total, kw, res)

        await asyncio.gather(*[_worker(i, k) for i, k in enumerate(self.keywords, 1)])
        fallback.sort(key=lambda pair: pair[0])
        return served, fallback

    async def run(
        self,
        *,
        on_progress: ProgressCallback | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> list[KeywordRankResult]:
        use_serper_fast = self.engine.name == "google" and await self._has_api_pool_available()
        if use_serper_fast:
            served, fallback = await self._run_serper_concurrent(
                on_progress=on_progress,
                should_stop=should_stop,
            )
            if not fallback or (should_stop and should_stop()):
                return [served[i] for i in sorted(served)]
            # Only remaining keywords whose Serper keys ran out mid-scan fall back to browser
            remaining_entries = fallback
            completed_offset = len(served)
        else:
            served = {}
            remaining_entries = list(enumerate(self.keywords, 1))
            completed_offset = 0

        if self.engine.name == "google" and is_server_mode():
            checker = GoogleSessionChecker()
            if not await checker.is_healthy(language=self.language):
                first_kw = remaining_entries[0][1] if remaining_entries else "Google"
                send_captcha_alert(keyword=first_kw, engine="Google")
                self.captcha_blocked = True
                self.blocked_keyword = first_kw
                for idx, kw in remaining_entries:
                    served[idx] = KeywordRankResult(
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
                return [served[i] for i in sorted(served)]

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

        # Only acquire SEO.job() lock for Google (which uses the shared persistent profile)
        lock_ctx = SEO.job() if self.engine.name == "google" else contextlib.nullcontext()
        with lock_ctx:
            try:
                if concurrency <= 1:
                    for pos, (orig_idx, kw) in enumerate(remaining_entries, 1):
                        if should_stop and should_stop():
                            break
                        if self.on_start and not use_serper_fast:
                            await self.on_start(orig_idx, total, kw)
                        served_via_api = False
                        try:
                            api_res = None if use_serper_fast else await self._try_google_api_pool(kw)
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
                        served[orig_idx] = res
                        if self.captcha_blocked:
                            break
                        if on_progress:
                            await on_progress(completed_offset + pos, total, kw, res)
                        if should_stop and should_stop():
                            break
                        if pos < len(remaining_entries) and not served_via_api:
                            delay = max(self.delay_seconds, 2.5) + random.uniform(0.8, 2.0)
                            await asyncio.sleep(delay)
                else:
                    sem = asyncio.Semaphore(concurrency)
                    done_count = completed_offset
                    progress_lock = asyncio.Lock()

                    async def _worker(orig_idx: int, kw: str) -> None:
                        nonlocal done_count
                        async with sem:
                            if should_stop and should_stop():
                                return
                            if self.on_start:
                                await self.on_start(orig_idx, total, kw)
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
                                served[orig_idx] = res
                                done_count += 1
                                cur = done_count
                            if on_progress:
                                await on_progress(cur, total, kw, res)
                            if not (should_stop and should_stop()):
                                await asyncio.sleep(random.uniform(0.5, 1.1))

                    await asyncio.gather(*[_worker(i, k) for i, k in remaining_entries])
            finally:
                if crawler_cm is not None:
                    with contextlib.suppress(Exception):
                        await crawler_cm.__aexit__(None, None, None)
        return [served[i] for i in sorted(served)]
