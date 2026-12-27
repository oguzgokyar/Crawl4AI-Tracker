---
id: pb-add-discovery-connector
title: Playbook — Yeni Keşif Bağlayıcısı Ekleme
type: playbook
status: active
scope: backend+frontend
tags:
  - playbook
  - connectors
source_files:
  - src/crawl4ai_tracker/adapters/connectors/base.py
  - src/crawl4ai_tracker/modules/keywords/service.py
  - src/crawl4ai_tracker/modules/keywords/router.py
  - web/src/features/keywords/DiscoveryPage.tsx
depends_on:
  - "[[keywords]]"
  - "[[adapters]]"
last_verified: 2026-12-27
---

# Playbook: Yeni Anahtar Kelime Keşif Kaynağı Ekleme

1. `src/crawl4ai_tracker/adapters/connectors/<kaynak>.py` oluştur; `list[DiscoveredKeyword]` döndür.
2. Harici kimlik gerekiyorsa `load_secret` ve `mark_verified` callback'lerini parametre olarak al (DB'ye doğrudan bağlanma); yeni provider gerekiyorsa `core/security.py` içindeki `VALID_PROVIDERS` ve `normalize_provider_payload`'a ekle.
3. `modules/keywords/schemas.py`, `service.py` ve `router.py` içine `/discover/<kaynak>` uç noktasını bağla; sonuçları `_save_discoveries` ile `keyword_discoveries` tablosuna yaz.
4. `web/src/features/keywords/DiscoveryPage.tsx` içindeki `SOURCES` listesine yeni sekmeyi ekle (`?source=<kaynak>` URL-senkronize).
5. [[keywords]] ve [[adapters]] kartlarını güncelle, `scripts/check.ps1` çalıştır.
