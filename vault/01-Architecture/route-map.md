---
id: arch-route-map
title: Özel URL Rotaları ve SPA History Fallback
type: architecture
status: active
scope: frontend
tags:
  - architecture
  - routing
  - frontend
source_files:
  - web/src/app/routes.ts
  - web/src/app/router.tsx
  - web/src/app/layout/AdminShell.tsx
  - src/crawl4ai_tracker/main.py
depends_on:
  - "[[ADR-002-dedicated-url-routes]]"
last_verified: 2026-12-27
---

# Özel URL Rotaları ve SPA History Fallback

Her ekran kendi kalıcı, paylaşılabilir ve F5 yenilemeye dayanıklı özel URL'sine sahiptir. Rotalar tek merkezden `web/src/app/routes.ts` yardımcılarıyla üretilir.

## Sistem Rotaları

| URL | Sayfa Bileşeni |
|---|---|
| `/` | Son aktif projenin `/overview` sayfasına veya `/projects` ekranına yönlendirir |
| `/projects` | `ProjectsPage` — Tüm projeler |
| `/schedules` | `GlobalSchedulesPage` — Merkezi zamanlayıcı takvimi |
| `/settings/vault` | `VaultPage` — Şifreli Kimlik Kasası |
| `/settings/api-pool` | `ApiPoolPage` — Serper.dev API Havuzu |
| `/settings/system` | `SystemHealthPage` — Doctor / Sistem Sağlığı |

## Proje Rotaları (`/projects/:domain/...`)

| URL | Query Parametreleri | Sayfa Bileşeni |
|---|---|---|
| `/projects/:domain/overview` | `?period=daily\|weekly\|monthly&engine=` | `OverviewPage` + `MoversSection` |
| `/projects/:domain/rankings` | `?engine=&vertical=&device=&q=&filter=&keyword=` | `RankingsPage` + `KeywordDetailSheet` |
| `/projects/:domain/matrix` | `?vertical=` | `MatrixPage` |
| `/projects/:domain/scan` | — | `ScannerPage` |
| `/projects/:domain/keywords` | — | `KeywordsPage` |
| `/projects/:domain/keywords/discover` | `?source=gsc\|ga4\|google_ads\|llm` | `DiscoveryPage` |
| `/projects/:domain/scheduler` | — | `SchedulerPage` |
| `/projects/:domain/indexnow` | — | `IndexNowPage` |
| `/projects/:domain/backlinks` | — | `BacklinksPage` |
| `/projects/:domain/integrations` | — | `IntegrationsPage` |

> [!note] History Fallback Kuralı
> FastAPI `_mount_spa` katmanı `/api/*` ve `/ws/*` dışındaki tüm bilinmeyen GET yollarını `web/dist/index.html` dosyasına döndürür. Bilinmeyen `/api/*` yolları daima `404 JSON` döner.
