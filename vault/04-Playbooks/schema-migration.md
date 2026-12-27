---
id: pb-schema-migration
title: Playbook — SQLite Şema Değişikliği ve Migrasyon
type: playbook
status: active
scope: backend
tags:
  - playbook
  - database
  - alembic
source_files:
  - src/crawl4ai_tracker/core/models.py
  - src/crawl4ai_tracker/core/database.py
  - alembic/env.py
depends_on:
  - "[[data-model]]"
last_verified: 2026-12-27
---

# Playbook: Veritabanı Şema Değişikliği

1. `src/crawl4ai_tracker/core/models.py` üzerinde SQLAlchemy 2.0 modelini ve gerekiyorsa bileşik indeksleri güncelle.
2. Mevcut lokal `seo_tracker.db` dosyalarının otomatik güncellenmesi için eklenen yeni sütunları `DatabaseManager._upgrade_existing_columns()` içine additive `ALTER TABLE` olarak ekle.
3. Versiyonlu migrasyon gerekiyorsa Alembic revizyonu üret:
   ```powershell
   uv run alembic revision --autogenerate -m "aciklama"
   uv run alembic upgrade head
   ```
4. Yeni alanı kapsayan pytest testi yaz ve [[data-model]] notunu güncelle.
5. `powershell -ExecutionPolicy Bypass -File scripts\check.ps1` çalıştır.
