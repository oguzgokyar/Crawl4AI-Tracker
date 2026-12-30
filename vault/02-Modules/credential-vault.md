---
id: mod-credential-vault
title: Credential Vault, OAuth & Google API Pool
type: module
status: active
scope: backend+frontend
tags:
  - module
  - security
  - credential-vault
source_files:
  - src/crawl4ai_tracker/core/security.py
  - src/crawl4ai_tracker/modules/vault/router.py
  - src/crawl4ai_tracker/modules/vault/service.py
  - src/crawl4ai_tracker/modules/vault/schemas.py
  - web/src/features/settings/VaultPage.tsx
  - web/src/features/settings/ModelPicker.tsx
  - web/src/features/settings/IntegrationsPage.tsx
  - web/src/features/settings/ApiPoolPage.tsx
depends_on:
  - "[[data-model]]"
  - "[[adapters]]"
last_verified: 2026-12-27
---

# Credential Vault & Google API Pool

> [!note] İsim Ayrımı
> Bu modül uygulamanın **şifreli kimlik bilgileri kasasıdır** (`modules/vault`). Proje dokümantasyon/AI hafıza kasası ise repo kökündeki `vault/` dizinidir.

## Sorumluluk
- **Vault Secrets:** GSC, GA4, Google Ads ve CLIProxyAPI anahtarlarını Fernet (`VAULT_MASTER_KEY` env veya yerel `.vault.key`) ile şifreler; API/UI'a yalnızca maskelenmiş özet döner. CLIProxyAPI modelleri hem kayıt öncesi (`POST /vault/cliproxy/probe-models`) hem kayıt sonrası (`GET /vault/cliproxy/{id}/models`) canlı havuzdan çekilip seçilebilir.
- **Domain Integrations:** Her domain için hangi Vault kayıtlarının kullanılacağını eşler.
- **Serper.dev API Pool:** Günlük kota sıfırlamalı çoklu Serper.dev anahtar rotasyonu (Web/Görsel/Video/Alışveriş; `google_api_keys`).

## Kritik Değişmezler (Invariants)
- Çözülmüş hassas alanlar (`client_secret`, `refresh_token`, `api_key`, `private_key`) hiçbir API yanıtında ham olarak dönmez.
- Bir Vault kaydı silindiğinde `domain_integrations` içindeki ilgili yabancı anahtar sütunları `NULL` olarak temizlenir.

## Yüzeyler
- **API:** `/api/v1/vault/*`, `/api/v1/projects/{domain}/integrations`, `/api/v1/settings/google-keys*`
- **Özel URL:** `/settings/vault`, `/settings/api-pool`, `/projects/:domain/integrations`
- **Test:** `tests/test_api_v2.py`, `tests/test_scanner_and_edge_cases.py`
