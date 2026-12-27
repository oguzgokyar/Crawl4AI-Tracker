---
id: ops-backlog
title: Sonraki Özellikler ve Teknik Backlog
type: operations
status: active
scope: backend+frontend
tags:
  - backlog
  - roadmap
source_files:
  - vault/00-Index.md
last_verified: 2026-12-27
---

# Backlog & Sonraki Geliştirmeler

## Yüksek Öncelikli Fikirler
- [ ] **Rakip Takibi (Competitor Watchlist):** Proje bazında 3–5 rakip domain tanımlayıp sıralama değişimlerini yan yana grafikle izleme.
- [ ] **Tablo Sanallaştırma (`@tanstack/react-virtual`):** 1.000+ kelimelik projelerde `RankingsPage` ve `DiscoveryPage` için sanal satır render'ı.
- [ ] **PDF / Haftalık Özet Rapor:** Seçili proje için tek tık yazdırılabilir veya paylaşılabilir haftalık SEO performans özeti.
- [ ] **Tarama Koşusu Karşılaştırma (Diff View):** Geçmiş iki `scan_run` kaydını yan yana seçip kazanan/kaybeden kelimeleri filtreleme.

## Teknik İyileştirmeler
- [ ] `web/` için Vitest + Testing Library ile temel bileşen ve routing birim testleri ekleme.
- [ ] `openapi-fetch` istemcisini doğrudan üretilen `schema.d.ts` `paths` tipine tam bağlama.
- [ ] Backlink ekran görüntüsü için modal lightbox önizleme bileşeni.
