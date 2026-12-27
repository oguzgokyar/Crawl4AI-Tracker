---
id: adr-003
title: Saf SEO Tracker Kapsamı (Legacy Köprüler ve Auth Hariç)
type: adr
status: accepted
scope: backend+frontend
tags:
  - adr
  - scope
source_files:
  - pyproject.toml
  - src/crawl4ai_tracker/main.py
last_verified: 2026-12-27
---

# ADR-003: Saf SEO Tracker Kapsamı (Legacy Köprüler ve Auth Hariç)

## Bağlam
v1 deposunda `host_bridges.py` (1.594 satır) ve `proxies_and_tools.py` (544 satır) içinde sunucu-spesifik Canva, TikTok, Google Vids, FileBrowser, Instagram Growth Agent köprüleri, sabit IP adresleri ve `edge-tts` bağımlılığı yer alıyordu.

## Karar
- Bu depo **yalnızca saf SEO Rank Tracker & SERP Intelligence** aracıdır. Tüm kapsam dışı köprüler, `disk_analyzer.html`, `static/pdfjs/` ve `edge-tts` tamamen kaldırıldı.
- Kullanım lokal / Vitrin içi olduğu için kullanıcı giriş/auth katmanı eklenmedi (harici API anahtarları için Fernet [[credential-vault]] korunur).
- MCP sunucu katmanı şimdilik kapsam dışı bırakıldı; arayüz yüzeyi REST + WebSocket + CLI ile sade tutulur.

## Sonuçlar
- Kod tabanı odaklı, hızlı kurulabilir ve AI bağlamında gürültüsüz hale geldi.
- Gelecekte AI ajanları hiçbir zaman bu depoya sabit IP, sunucu köprüsü veya gereksiz login duvarı eklememelidir.
