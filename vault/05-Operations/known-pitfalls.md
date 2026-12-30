---
id: ops-known-pitfalls
title: Bilinen Tuzaklar ve Anti-Regresyon Hafızası
type: operations
status: active
scope: backend+frontend
tags:
  - pitfalls
  - ai-memory
  - troubleshooting
source_files:
  - pyproject.toml
  - web/pnpm-workspace.yaml
  - src/crawl4ai_tracker/adapters/engines/google.py
  - web/src/app/layout/CommandMenu.tsx
last_verified: 2026-12-27
---

# Bilinen Tuzaklar (Anti-Regresyon Hafızası)

> [!danger] Geliştirmeden Önce Oku
> Aşağıdaki maddeler gerçek geliştirme/test oturumlarında çözülmüş tuzaklardır. Aynı hataya tekrar düşmemek için değişikliklerde bu kurallara uyun.

## Ortam & Araçlar (Windows / PowerShell)
- **PowerShell 5.1 ExecutionPolicy:** `pnpm` yerine `pnpm.cmd` çalıştırın; `&&` yerine `; if ($LASTEXITCODE -eq 0)` kullanın.
- **PowerShell Native Exit Code:** `$ErrorActionPreference = "Stop"` harici komutların (ruff, pytest, pnpm) hata kodunu durdurmaz; `scripts/check.ps1` içindeki `Invoke-Checked` gibi `$LASTEXITCODE` kontrolü şarttır.
- **Windows Click Wildcard Expansion (`python -m uvicorn --forwarded-allow-ips *`):** Click 8+ Windows'ta varsayılan `windows_expand_args=True` ile CLI argümanlarındaki `*` karakterini mevcut dizindeki tüm dosyalara genişletir ve `uvicorn` `Got unexpected extra arguments` ile çöker. `supervisor.py` içinde CLI bayrağı yerine ortam değişkeni (`FORWARDED_ALLOW_IPS=*`) kullan.
- **pnpm v11/v12 Build Scripts:** `esbuild` ve `@tailwindcss/oxide` izinleri `web/package.json` içinde değil `web/pnpm-workspace.yaml` altında `allowBuilds:` olarak tanımlanır.

## Backend & Python
- **Google SERP Bot Sinyali:** Google arama URL'sinde asla `&num=` parametresi kullanma; sayfalama `&start=10, 20...` ile ve tek `www.google.com` alan adıyla (`gl/hl`) yapılır.
- **SQLAlchemy Async + Pyright:** `delete()` / `update()` sonucundaki `rowcount` özelliği Pyright'ta `Result` üzerinde tanımlı değildir; `int(getattr(res, "rowcount", 0) or 0)` kullan.
- **Pytest-Asyncio:** `pyproject.toml` içinde `asyncio_default_fixture_loop_scope = "function"` ayarını koru.
- **Loop Değişkeni Yakalama (Ruff B023):** `for` döngüsü içinde tanımlanan async callback'lerde (`_on_progress`) döngü değişkenlerini varsayılan parametreyle (`_eng=eng_name`) bağla.
- **RSA İmzalama Tipi:** `load_pem_private_key()` dönüşünü `isinstance(key, RSAPrivateKey)` ile daralt (Pyright uyumu).
- **Google Ads API v23 & Erişim Düzeyi:** Eski `v18–v21` uç noktaları HTML 404 dönerek `resp.json()` hatası verir (`v23` + `_safe_json` kullan). Ayrıca Google Ads API erişim seviyesi artık Google Cloud Console'dan yönetilir; `KeywordPlanIdeaService` (`generateKeywordIdeas` / `generateKeywordHistoricalMetrics`) için Explorer yetmez, **Brand Verification + Basic Access** gerekir.
- **Windows Persistent Chromium Profil Kilidi:** Yerel CAPTCHA doğrulama penceresi (`launch_local_captcha_browser`) açıkken `SEO.profile` kilitlenir; `is_captcha_browser_open()` kontrol edilmeden `GoogleSessionChecker` başlatılırsa profil kilidi hatası verir. Ayrıca `engine_runner`, `google_session` ve `launch_local_captcha_browser` mutlaka `build_google_browser_spec()` ile aynı UA/viewport/locale ayarını kullanmalıdır.
- **Docker `site-packages` vs `web/dist`:** `pip install .` paketi `site-packages` içine kurduğu için `PROJECT_ROOT` Docker'da `/usr/local/lib/...` olur; `web_dist_dir` mutlaka `SEO_WEB_DIST_DIR` veya `Path.cwd() / "web" / "dist"` üzerinden çözülmeli ve `uvicorn` reverse proxy (Coolify/Traefik) arkasında `proxy_headers=True, forwarded_allow_ips="*"` ile çalışmalıdır.
- **Multi-Stage Dockerfile Global `ARG`:** `FROM ${BASE_IMAGE}` içinde kullanılan `ARG BASE_IMAGE=...` mutlaka ilk `FROM` öncesinde (dosyanın en tepesinde) tanımlanmalıdır; iki `FROM` arasında yazılırsa önceki stage kapsamına düşer ve `base name (${BASE_IMAGE}) should not be blank` hatası verir.
- **FastMCP `session_manager.run()` + Pytest Asyncio Teardown:** `mcp` SDK'nın `StreamableHTTPSessionManager.run()` metodu içeride `anyio.create_task_group()` açar; FastAPI lifespan'ında doğrudan `async with` yapıldığında `pytest-asyncio` fixture teardown'u farklı bir task'ta çalıştığı için `Attempted to exit cancel scope in a different task` hatası verir. `main.py` içinde ayrı bir `asyncio.Task` (`_run_mcp_manager` + `Event`) içinde girip çıkararak task eşliğini koru.
- **FastMCP VPS / Özel Alan Adı Host Koruması:** `mcp` SDK varsayılan DNS rebinding koruması yalnızca `localhost` `Host` başlığını kabul edip özel alan adlarında `421` döndürür; `TransportSecuritySettings(enable_dns_rebinding_protection=False)` (veya `SEO_AGENT_ALLOWED_HOSTS` tanımlıysa allowlist) kullan.

## Frontend & UI
- **Türkçe Locale + Tailwind `uppercase`:** `cmdk` gibi kapsayıcılarda `uppercase` sınıfını tüm `Command.Group` üzerine verme (URL yolları `/OVERVİEW` gibi bozulur); yalnızca başlığa (`[&_[cmdk-group-heading]]:uppercase`) uygula.
- **SPA History Fallback:** Yeni bir üst düzey rota eklendiğinde `/api/*` veya `/ws/*` ile çakışmadığından emin ol.
- **Obsidian Bases YAML:** `properties:` altında not alanları `note.` öneki ister; `sort` yönü büyük harf `ASC`/`DESC` olmalıdır.
