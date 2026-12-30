"""MCP server instructions, read-only resources, and SEO workflow prompts."""

from __future__ import annotations

import json
from collections.abc import Callable

from mcp.server.fastmcp import FastMCP

from ...core.database import DatabaseManager
from . import gateway_service

MCP_INSTRUCTIONS = """Crawl4AI Tracker — SEO Rank Tracker, SERP Intelligence & Google Integrations MCP Server.

Recommended workflow for AI agents and SEO content generators:
1. Start with `manage_projects(action="list")` to discover tracked brand domains and see which integrations (GSC, GA4, Google Ads, LLM) are linked to each domain.
2. For writing or optimizing SEO content, prefer `get_content_brief_data(domain, keyword)` — it combines live SERP (organic top results, People Also Ask, related searches, SERP features), existing brand ranking history, GSC clicks/impressions, and Google Ads volume/CPC in ONE call.
3. For brand performance audits, call `get_brand_overview(domain)` and `get_rank_changes(domain, period="weekly")`.
4. Only call `query_gsc`, `query_ga4`, or `query_google_ads` on domains where the corresponding `has_*` flag is true.
5. Respect cache: leave `force_refresh=False` unless the user explicitly asks for fresh live data.
6. Never expect raw API keys or OAuth tokens — all integrations run through the internal Zero-Secret Vault.
"""


def register_resources_and_prompts(
    mcp: FastMCP, *, db_getter: Callable[[], DatabaseManager]
) -> None:
    """Attach read-only resources and reusable SEO workflow prompts to FastMCP."""

    @mcp.resource("crawl4ai://guide")
    def resource_guide() -> str:
        """Usage guide and best-practice workflows for Crawl4AI Tracker MCP."""
        return MCP_INSTRUCTIONS

    @mcp.resource("crawl4ai://projects")
    async def resource_projects() -> str:
        """JSON list of all tracked brand domains and their linked Google integrations."""
        async with db_getter().session_factory() as session:
            items = await gateway_service.list_agent_projects(session)
        return json.dumps([i.model_dump() for i in items], ensure_ascii=False, indent=2)

    @mcp.prompt()
    def seo_content_brief(domain: str, keyword: str, location: str = "tr") -> str:
        """Generate a data-backed SEO content brief for a target keyword and brand."""
        return (
            f"'{domain}' markası için '{keyword}' anahtar kelimesinde kapsamlı bir SEO içerik brifi hazırla.\n"
            f"1. Önce `get_content_brief_data(domain='{domain}', keyword='{keyword}', location='{location}')` çağır.\n"
            f"2. İlk 10 rakibin başlıklarını, People Also Ask sorularını, ilgili aramaları ve varsa GSC/Ads metriklerini analiz et.\n"
            f"3. Hedef arama niyeti, önerilen H1/H2/H3 iskeleti, SSS bölümü, kelime/kapsam boşlukları ve dahili link önerileri üret."
        )

    @mcp.prompt()
    def weekly_rank_audit(domain: str) -> str:
        """Audit weekly brand ranking changes, top movers, and quick-win keywords."""
        return (
            f"'{domain}' için haftalık SEO performans ve sıralama değişim raporu çıkar.\n"
            f"1. `get_brand_overview(domain='{domain}')` ve `get_rank_changes(domain='{domain}', period='weekly')` çağır.\n"
            f"2. Eğer GSC bağlıysa `query_gsc(domain='{domain}', days=28, compare_previous=True)` ile tıklama/CTR değişimini doğrula.\n"
            f"3. En çok yükselenler, düşenler, sayfa-2 hızlı kazanım fırsatları ve öncelikli aksiyon listesi sun."
        )

    @mcp.prompt()
    def gsc_quick_wins(domain: str, days: int = 28) -> str:
        """Find high-impression, low-CTR or page-2 quick-win opportunities from GSC + SERP."""
        return (
            f"'{domain}' için son {days} günün GSC hızlı kazanım (quick-win) fırsatlarını bul.\n"
            f"1. `query_gsc(domain='{domain}', days={days}, dimensions=['query', 'page'], limit=100)` çağır.\n"
            f"2. Pozisyonu 4-20 arasında ve gösterimi yüksek ama CTR'ı düşük en iyi 5 sorguyu seç.\n"
            f"3. İlk 3 fırsat için `serp_lookup` ile SERP rakiplerini inceleyip başlık/meta ve içerik iyileştirme önerileri ver."
        )
