---
id: adr-004
title: Contract-First OpenAPI → TypeScript Tip Zinciri
type: adr
status: accepted
scope: backend+frontend
tags:
  - adr
  - ai-dx
  - openapi
source_files:
  - src/crawl4ai_tracker/cli.py
  - web/package.json
  - scripts/check.ps1
last_verified: 2026-12-27
---

# ADR-004: Contract-First OpenAPI → TypeScript Tip Zinciri

## Bağlam
Backend Pydantic şemaları ile frontend TypeScript tipleri elle senkronize edildiğinde alan adı kaymaları (drift) ve AI halüsinasyonları oluşur.

## Karar
- Tek şema kaynağı backend Pydantic v2 modelleridir.
- `uv run crawl4ai-tracker export-openapi --output web/openapi.json` ve `pnpm.cmd --dir web run gen:api` ile `web/src/shared/api/schema.d.ts` otomatik üretilir.
- `scripts/check_vault.py` aynı `web/openapi.json` dosyasından `vault/01-Architecture/api-surface.generated.md` özetini günceller.

## Sonuçlar
- Backend şeması değiştiğinde tek doğrulama komutu (`scripts/check.ps1`) hem TypeScript derlemesini hem Vault API yüzeyini güncel tutar.
