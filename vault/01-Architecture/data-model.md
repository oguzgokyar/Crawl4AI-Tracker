---
id: arch-data-model
title: SQLite WAL Veri Modeli
type: architecture
status: active
scope: backend
tags:
  - architecture
  - database
  - sqlite
source_files:
  - src/crawl4ai_tracker/core/models.py
  - src/crawl4ai_tracker/core/database.py
  - src/crawl4ai_tracker/core/migrate_legacy.py
  - alembic/env.py
depends_on:
  - "[[ADR-001-fastapi-async-sqlite-wal]]"
last_verified: 2026-12-27
---

# SQLite WAL Veri Modeli

Tek doğru veri kaynağı (Single Source of Truth) asenkron `sqlite+aiosqlite` veritabanıdır (`seo_tracker.db` veya `$SEO_DATA_DIR/seo_tracker.db`).

## Bağlantı PRAGMA Ayarları
Her bağlantıda otomatik uygulanır:
- `PRAGMA journal_mode=WAL;`
- `PRAGMA synchronous=NORMAL;`
- `PRAGMA foreign_keys=ON;`
- `PRAGMA busy_timeout=10000;`

## Tablo Envanteri (13 Tablo)

| Tablo | Sahip Modül | Amaç |
|---|---|---|
| `projects` | [[projects]] | Takip edilen benzersiz alan adları |
| `keywords` | [[keywords]] | Aktif (`is_excluded=0`) ve hariç (`is_excluded=1`) kelime havuzu |
| `scan_runs` | [[rankings]] | Her motor/cihaz/kanal tarama koşusunun üst kaydı |
| `rankings` | [[rankings]] | Sıra, önceki sıra, SERP özellikleri JSON, ilk 10 rakip JSON |
| `schedules` | [[scheduler]] | Timezone-aware plan + `claim_token` atomik kilit |
| `indexnow_keys`, `indexnow_submissions` | [[indexnow]] | IndexNow anahtarları ve gönderim geçmişi |
| `backlink_profiles`, `backlink_submissions` | [[backlinks]] | Dizin tanıtım profilleri ve başvuru kayıtları |
| `vault_secrets`, `domain_integrations` | [[credential-vault]] | Fernet şifreli kimlikler ve domain eşleştirmeleri |
| `google_api_keys` | [[credential-vault]] | Günlük kotalı Serper.dev Google SERP API havuzu |
| `keyword_discoveries` | [[keywords]] | GSC/GA4/Ads/LLM aday kelime önbelleği |
| `browser_runtime_config` | [[system]] | Kalıcı Playwright Chromium yolu, izole profil ve CDP tercihi |

> [!warning] Değişmez Kural
> `reports/<domain>/*.json` veya `.schedule.lock` gibi paralel dosya depolamaları geri getirilmez. Export'lar (CSV/MD) DB'den anlık üretilir. Eski veriler yalnızca `crawl4ai-tracker migrate-legacy` ile tek yönlü içe aktarılır.
