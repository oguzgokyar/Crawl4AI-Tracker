---
id: adr-001
title: FastAPI + Async SQLite WAL Tek Veri Kaynağı
type: adr
status: accepted
scope: backend
tags:
  - adr
  - backend
  - database
source_files:
  - src/crawl4ai_tracker/main.py
  - src/crawl4ai_tracker/core/database.py
  - src/crawl4ai_tracker/core/models.py
last_verified: 2026-12-27
---

# ADR-001: FastAPI + Async SQLite WAL Tek Veri Kaynağı

## Bağlam
v1 mimarisinde AioHTTP sunucusu global mutable değişkenler (`is_scanning`, `paused_scan_context`) ve çift veri kaynağı (`reports/<domain>/*.json` + senkron `sqlite3`) kullanıyordu. Bu durum event loop bloklamalarına, dosya kilidi uyumsuzluklarına ve O(N) disk taramasına yol açıyordu.

## Karar
- Web katmanı **FastAPI + Pydantic v2**'ye taşındı; paylaşılan durum `app.state` üzerinden enjekte edilir.
- Depolama tek kaynağa indirildi: **SQLite (WAL) + SQLAlchemy 2.0 Async (`aiosqlite`) + Alembic**.
- Eski JSON/TXT raporları için tek yönlü `migrate-legacy` komutu sağlandı.

## Sonuçlar
- Otomatik OpenAPI 3.1 şeması ve yüksek hızlı doğrulama elde edildi.
- Çoklu motor matrisi ve 30 günlük trendler disk taraması olmadan milisaniyeler içinde sorgulanır.
- Zamanlayıcı kilitleri dosya kilidi yerine atomik SQLite `UPDATE` ile platform bağımsız çalışır.
