---
id: mod-projects
title: Projects & Overview KPI Modülü
type: module
status: active
scope: backend+frontend
tags:
  - module
  - projects
source_files:
  - src/crawl4ai_tracker/modules/projects/router.py
  - src/crawl4ai_tracker/modules/projects/service.py
  - src/crawl4ai_tracker/modules/projects/movers.py
  - src/crawl4ai_tracker/modules/projects/schemas.py
  - web/src/features/projects/ProjectsPage.tsx
  - web/src/features/overview/OverviewPage.tsx
  - web/src/features/overview/MoversSection.tsx
depends_on:
  - "[[data-model]]"
  - "[[rankings]]"
last_verified: 2026-12-27
---

# Projects & Overview

## Sorumluluk
Alan adı (proje) yaşam döngüsü (CRUD) ve proje bazlı yönetici özeti (KPI, 30 günlük görünürlük trendi, günlük/haftalık/aylık ve arama motoru filtreli tüm yükselen/düşen kelime listesi, motor kapsamı, zamanlayıcı ve Serper.dev API havuzu kotası).

## Kritik Değişmezler (Invariants)
- Alan adları her zaman `core.domain.normalize_domain()` ile temizlenir (`https://`, `www.`, path ve port arındırılır).
- Proje silme (`DELETE /api/v1/projects/{domain}`) ilişkili tüm 11 tablodaki kayıtları atomik olarak temizler.
- Görünürlük skoru formülü: İlk 30 sıradaki her kelime için `(31 - rank) / 30` ağırlığının aktif kelime sayısına yüzdelik oranıdır.

## Yüzeyler
- **API:** `GET/POST /api/v1/projects`, `DELETE /api/v1/projects/{domain}`, `GET /api/v1/projects/{domain}/overview`, `GET /api/v1/projects/{domain}/movers`
- **Özel URL:** `/projects`, `/projects/:domain/overview`
- **Test:** `tests/test_api_v2.py`, `tests/test_scanner_and_edge_cases.py`
