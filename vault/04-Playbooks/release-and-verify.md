---
id: pb-release-and-verify
title: Playbook — Tam Doğrulama, Build ve Yayın
type: playbook
status: active
scope: infra
tags:
  - playbook
  - ci
  - release
source_files:
  - scripts/check.ps1
  - scripts/check_vault.py
  - Dockerfile
  - vitrin_run.py
  - .github/workflows/ci.yml
last_verified: 2026-12-27
---

# Playbook: Doğrulama, Build ve Yayın

## Tek Komutlu Tam Doğrulama
```powershell
powershell -ExecutionPolicy Bypass -File scripts\check.ps1
```
Bu komut sırasıyla şu 6 kapıyı doğrular:
1. `uv run ruff check src tests` (Python lint)
2. `uv run pyright` (Python statik tip kontrolü)
3. `uv run pytest -v` (Birim + API + WebSocket testleri)
4. OpenAPI → `web/src/shared/api/schema.d.ts` üretimi
5. `scripts/check_vault.py` (Vault tazelik, wikilink, modül kapsamı ve `api-surface.generated.md` güncellemesi)
6. `pnpm.cmd --dir web run typecheck` + `build`

## Çalışma Zamanı & Sağlık Kontrolü
```powershell
uv run crawl4ai-tracker doctor --full
uv run python vitrin_run.py
```
