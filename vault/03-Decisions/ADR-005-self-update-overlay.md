---
id: adr-005
title: Düşük CPU, Konteynersiz GitHub Release Prebuilt Bundle Self-Update
type: adr
status: accepted
scope: backend+frontend
tags:
  - adr
  - deployment
  - self-update
source_files:
  - .github/workflows/release-bundle.yml
  - src/crawl4ai_tracker/core/supervisor.py
  - src/crawl4ai_tracker/modules/system/updater.py
  - web/src/features/settings/UpdateCard.tsx
last_verified: 2026-12-30
---

# ADR-005: Düşük CPU, Konteynersiz GitHub Release Prebuilt Bundle Self-Update

## Bağlam
Küçük VPS / Coolify konteynerlerinde `vite build` veya Docker yeniden derlemesi yüksek CPU/RAM tüketir ve konteyner kesintisi yaratır. Ek olarak konteyner içinde `git`, `node` veya harici webhook aracı kurulumu istenmemektedir.

## Karar
- `.github/workflows/release-bundle.yml` her `main` push'unda frontend (`web/dist`) derlemesini GitHub Actions üzerinde yapar ve `src/crawl4ai_tracker` + `web/dist` + `pyproject.toml` içeriğini ~600 KB'lık `crawl4ai-tracker-bundle.tar.gz` + `manifest.json` olarak `latest` GitHub Release altına yükler.
- Uygulama PID 1'de çalışan hafif Python supervisor (`crawl4ai-tracker supervise` / `vitrin_run.py`) ile `uvicorn` alt sürecini yönetir.
- `UpdateManager` (`app.state.updater`) yalnızca `manifest.json` ve SHA256 doğrulamalı paketi `/data/updates/releases/<sha>` altına atomik olarak açar, SQLite WAL checkpoint çalıştırır ve `exit(75)` ile yalnızca `uvicorn` alt sürecini 1–2 saniyede yeniler (konteyner kapanmaz).
- Yeni sürüm 10 saniye içinde çökerse supervisor otomatik olarak `previous` sürümüne geri döner (rollback); `deps_hash` değişmişse (yeni PyPI/Playwright paketi) sıcak geçiş engellenip Coolify Redeploy önerilir.

## Sonuçlar
- Kod ve arayüz güncellemeleri VPS'te sıfır build CPU'su ve sıfır konteyner yeniden başlatmasıyla ~2–3 saniyede uygulanır.
- `/data/updates` kalıcı volume altında olduğu için sürüm reboot sonrası da korunur; daha yeni Docker imajı geldiğinde (`image_built_at > overlay.built_at`) eski overlay otomatik devre dışı kalır.
