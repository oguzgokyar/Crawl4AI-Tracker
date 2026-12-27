---
id: mod-template
title: "<Modül Adı>"
type: module
status: draft
scope: backend+frontend
tags:
  - module
source_files:
  - src/crawl4ai_tracker/modules/<isim>/router.py
  - src/crawl4ai_tracker/modules/<isim>/service.py
  - src/crawl4ai_tracker/modules/<isim>/schemas.py
depends_on:
  - "[[data-model]]"
last_verified: YYYY-MM-DD
---

# <Modül Adı>

## Sorumluluk
Tek cümlelik net kapsam tanımı.

## Kritik Değişmezler (Invariants)
- Değişmez 1
- Değişmez 2

## Yüzeyler
- **API:** `/api/v1/...`
- **Özel URL:** `/projects/:domain/...`
- **Test:** `tests/test_...py`
