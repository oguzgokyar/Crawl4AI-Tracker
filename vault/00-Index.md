---
id: vault-index
title: Crawl4AI Tracker — AI Mühendislik Bilgi Kasası
type: index
status: active
scope: backend+frontend
tags:
  - moc
  - architecture
  - ai-memory
source_files:
  - AGENTS.md
  - pyproject.toml
  - src/crawl4ai_tracker/main.py
  - web/src/app/router.tsx
last_verified: 2026-12-27
---

# Crawl4AI Tracker — Bilgi Kasası (MOC)

> [!info] AI Okuma Protokolü
> Geliştirmeye başlamadan önce yalnızca görevinle ilgili **1–2 modül kartını** ve [[known-pitfalls|Öğrenilmiş Tuzaklar]] notunu oku. Tüm kasayı bağlama yükleme.

## 1. Mimari Haritalar
- [[system-overview|Sistem Mimarisi & Çalışma Modları]]
- [[data-model|SQLite WAL Veri Modeli]]
- [[route-map|Özel URL Rotaları & SPA Fallback]]
- [[api-surface.generated|Otomatik Üretilen API Yüzeyi]]
- [[architecture.canvas|Görsel Mimari Canvas]]

## 2. Dikey Modüller (`02-Modules/`)
- [[projects|Projects & Overview]] · [[rankings|Rankings & Matrix]] · [[scanner|Live Scanner & CAPTCHA]]
- [[keywords|Keywords & Discovery]] · [[scheduler|Timezone Scheduler]] · [[indexnow|IndexNow]]
- [[backlinks|Backlink Pilot]] · [[credential-vault|Credential Vault & API Pool]] · [[system|System & Doctor]]
- [[agent_api|Agent Data API & MCP Gateway]] · [[adapters|Engines, Browser & Connectors]]

## 3. Mimari Kararlar (ADR)
- [[ADR-001-fastapi-async-sqlite-wal]]
- [[ADR-002-dedicated-url-routes]]
- [[ADR-003-pure-seo-scope-no-auth]]
- [[ADR-004-contract-first-openapi]]
- [[ADR-005-self-update-overlay]]
- [[ADR-006-agent-api-and-mcp-gateway]]

## 4. Uygulama Reçeteleri (`04-Playbooks/`)
- [[add-search-engine|Yeni Arama Motoru Ekleme]]
- [[add-feature-module|Yeni Modül & Özel Sayfa Ekleme]]
- [[add-discovery-connector|Yeni Keşif Kaynağı Ekleme]]
- [[schema-migration|Veritabanı Şema Değişikliği]]
- [[release-and-verify|Doğrulama, Build ve Yayın]]

## 5. Operasyon & Canlı Hafıza
- [[known-pitfalls|Bilinen Tuzaklar & Anti-Regresyon]]
- [[backlog|Sonraki Özellikler & Backlog]]
- [[2026-12-27-v2-architecture|Son Oturum Devir Notu]]

## 6. Obsidian Veritabanı Görünümleri (Bases)
- ![[Modules.base]]
- [[Decisions.base|ADR Karar Tablosu]] · [[Vault-Overview.base|Tüm Kasa Envanteri]]
