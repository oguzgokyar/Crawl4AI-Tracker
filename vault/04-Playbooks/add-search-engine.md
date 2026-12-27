---
id: pb-add-search-engine
title: Playbook — Yeni Arama Motoru Ekleme
type: playbook
status: active
scope: backend
tags:
  - playbook
  - engines
source_files:
  - src/crawl4ai_tracker/adapters/engines/base.py
  - src/crawl4ai_tracker/adapters/engines/__init__.py
  - tests/test_engines_and_scheduling.py
depends_on:
  - "[[adapters]]"
last_verified: 2026-12-27
---

# Playbook: Yeni Arama Motoru Ekleme

1. `src/crawl4ai_tracker/adapters/engines/<motor>.py` dosyasını oluştur.
2. `BaseEngine` sınıfından türet, `@register_engine("<motor>")` dekoratörünü ekle ve `display_name`, `supports_verticals`, `build_search_url()`, `parse_results()` metodlarını uygula.
3. `src/crawl4ai_tracker/adapters/engines/__init__.py` içine yeni modülü import et.
4. `tests/test_engines_and_scheduling.py` içine URL üretim ve HTML parse testi ekle.
5. `vault/02-Modules/adapters.md` içindeki `source_files` listesini güncelle.
6. `powershell -ExecutionPolicy Bypass -File scripts\check.ps1` çalıştır.

> [!tip] Otomatik Yayılım
> `/api/v1/system/meta` ve Frontend `ScannerPage` kayıtlı motorları dinamik olarak okur; ekstra backend router değişikliği gerekmez.
