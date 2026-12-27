---
id: pb-add-feature-module
title: Playbook — Yeni Modül ve Özel URL Sayfası Ekleme
type: playbook
status: active
scope: backend+frontend
tags:
  - playbook
  - module
source_files:
  - src/crawl4ai_tracker/main.py
  - web/src/app/routes.ts
  - web/src/app/router.tsx
  - web/src/app/layout/AdminShell.tsx
  - web/src/app/layout/CommandMenu.tsx
depends_on:
  - "[[ADR-002-dedicated-url-routes]]"
  - "[[ADR-004-contract-first-openapi]]"
last_verified: 2026-12-27
---

# Playbook: Yeni Modül ve Özel Sayfa Ekleme

## Backend
1. `src/crawl4ai_tracker/modules/<isim>/` altında `__init__.py`, `schemas.py`, `service.py`, `router.py` oluştur (dosyaları <300 satır tut).
2. Yeni tablo gerekiyorsa [[schema-migration]] reçetesini uygula.
3. Router'ı `src/crawl4ai_tracker/main.py` içindeki `api_v1` listesine ekle.
4. `tests/` altında async API testi yaz.

## Kontrat & Frontend
5. OpenAPI ve TS tiplerini güncelle:
   ```powershell
   uv run crawl4ai-tracker export-openapi --output web/openapi.json
   pnpm.cmd --dir web run gen:api
   ```
6. `web/src/features/<isim>/` altında sayfayı oluştur (yalnızca `apiFetch` + TanStack Query; raw `fetch` ve `any` yok).
7. Özel URL'yi şu 4 yere bağla: `routes.ts`, `router.tsx` (lazy), `AdminShell.tsx` (sidebar), `CommandMenu.tsx` (`⌘K`).

## Vault & Doğrulama
8. `vault/99-Templates/module-card.md` şablonundan `vault/02-Modules/<isim>.md` oluştur ve [[00-Index]] + [[route-map]] notlarına bağla.
9. `powershell -ExecutionPolicy Bypass -File scripts\check.ps1` çalıştır.
