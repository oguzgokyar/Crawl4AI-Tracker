---
id: mod-scheduler
title: Timezone-Aware Scheduler Modülü
type: module
status: active
scope: backend+frontend
tags:
  - module
  - scheduler
source_files:
  - src/crawl4ai_tracker/modules/scheduler/arithmetic.py
  - src/crawl4ai_tracker/modules/scheduler/service.py
  - src/crawl4ai_tracker/modules/scheduler/router.py
  - src/crawl4ai_tracker/modules/scheduler/schemas.py
  - web/src/features/scheduler/SchedulerPage.tsx
  - web/src/features/scheduler/GlobalSchedulesPage.tsx
depends_on:
  - "[[scanner]]"
  - "[[data-model]]"
last_verified: 2026-12-27
---

# Timezone-Aware Scheduler

## Sorumluluk
Proje bazlı aralıklı (`interval`) veya sabit saatli (`fixed_time`) otomatik tarama planlaması, saat dilimi ve izinli çalışma penceresi hesaplaması ve arka plan zamanlayıcı döngüsü.

## Kritik Değişmezler (Invariants)
- Zaman damgaları veritabanında daima **UTC ISO-8601** olarak saklanır; pencere ve sabit saat kontrolleri `ZoneInfo(timezone)` ile yerel saate çevrilir.
- Dosya kilidi (`.schedule.lock`) yasaktır; görev sahiplenme SQLite atomik `UPDATE schedules SET claim_token=... WHERE claim_token IS NULL` ile yapılır.
- `SEO_ENABLE_SCHEDULER=0` verildiğinde arka plan döngüsü başlamaz (testler ve CLI komutları için kritik).

## Yüzeyler
- **API:** `GET /api/v1/schedules`, `GET/PUT /api/v1/projects/{domain}/schedule`
- **Özel URL:** `/schedules`, `/projects/:domain/scheduler`
- **Test:** `tests/test_engines_and_scheduling.py`, `tests/test_api_v2.py`
