---
id: adr-002
title: Özel URL Rotaları ve FastAPI SPA History Fallback
type: adr
status: accepted
scope: frontend
tags:
  - adr
  - routing
  - ux
source_files:
  - web/src/app/routes.ts
  - web/src/app/router.tsx
  - src/crawl4ai_tracker/main.py
last_verified: 2026-12-27
---

# ADR-002: Özel URL Rotaları ve SPA History Fallback

## Bağlam
v1 tek dosya `dashboard.html` içinde tüm sekmeler `/` adresinde `switchView()` ile gizlenip açılıyordu. Sayfa yenilendiğinde (F5) bağlam kayboluyor, link paylaşımı ve tarayıcı geri/ileri navigasyonu çalışmıyordu.

## Karar
- Her proje ve sistem görünümü kendi özel URL rotasına bağlandı (`/projects/:domain/overview`, `/rankings`, `/matrix`, `/scan`, `/keywords`, `/keywords/discover`, `/scheduler`, `/indexnow`, `/backlinks`, `/integrations`, `/projects`, `/schedules`, `/settings/*`).
- Tablo filtreleri ve kelime detay çekmecesi URL query string'de (`?engine=...&keyword=...`) tutulur.
- FastAPI `_mount_spa` bilinmeyen non-API GET isteklerini `web/dist/index.html` dosyasına döndürür.

## Sonuçlar
- Her sayfa ve kelime detayı doğrudan yeni sekmede açılabilir ve F5 yenilemeye dayanıklıdır.
- Yeni sayfa eklerken daima `web/src/app/routes.ts` ve `web/src/app/router.tsx` birlikte güncellenmelidir.
