# AGENTS.md — Crawl4AI Tracker Mimari Anayasası

Bu depo **modern, hızlı, modüler ve AI kodlama araçlarıyla tam entegre** bir SEO Rank Tracker & SERP Intelligence platformudur.
Kod üretirken veya değişiklik yaparken aşağıdaki kurallara kesinlikle uyun.

---

## 1. Proje Yapısı

```text
src/crawl4ai_tracker/
├── main.py                # FastAPI app factory, lifespan, SPA static + history fallback
├── cli.py                 # CLI (serve, scan, doctor, migrate-legacy)
├── core/                  # Config, Async SQLite (WAL), SQLAlchemy ORM, EventBus, Exceptions, VaultCrypto
├── adapters/
│   ├── browser/           # Embedded Playwright vs Server CDP, Google session & API pool
│   ├── engines/           # Arama motoru adaptörleri (@register_engine)
│   └── connectors/        # Keşif adaptörleri (GSC, GA4, Google Ads, LLM Site Analyzer)
└── modules/               # Vertical Slice iş modülleri (router, schemas, service, repository)
    ├── projects/          # Proje CRUD + Overview KPI & trend agregasyonları
    ├── rankings/          # Sıralama sorguları, kelime detay geçmişi, motor matrisi, CSV/MD export
    ├── scanner/           # ScanOrchestrator state machine + canlı WebSocket olayları + CAPTCHA akışı
    ├── keywords/          # Aktif/Hariç kelime havuzu + çok kaynaklı keşif
    ├── scheduler/         # Timezone-aware zamanlayıcı + DB tabanlı atomic claim/lock
    ├── indexnow/          # IndexNow anahtar doğrulama, sitemap ayrıştırma ve gönderim
    ├── backlinks/         # Backlink Pilot profil, katalog, gönderim ve ekran görüntüleri
    ├── vault/             # Şifreli kasa, Google OAuth, domain entegrasyon haritası & API havuzu
    └── system/            # Sistem bilgisi, sağlık kontrolü (doctor), motor/konum meta verileri

web/                       # React 19 + TypeScript (strict) + Vite + Tailwind v4 + TanStack Router/Query/Table
├── src/app/               # Router (özel URL rotaları), Providers, AdminShell, CommandMenu, LiveScanDrawer
├── src/shared/            # OpenAPI'den üretilen tipler (api/schema.d.ts), client, stores, ui/, components/
└── src/features/          # Her modül kendi klasöründe izole bileşenler ve sayfalar
```

---

## 2. Mimari Kurallar

1. **Dosya Boyutu & Tek Sorumluluk:** Kaynak dosyaları odaklı ve ideal olarak **<300 satır** tutun.
2. **Katman Sınırları (Backend):**
   - `router.py` yalnızca HTTP giriş/çıkış ve Pydantic şema dönüşümü yapar; doğrudan SQL yazmaz.
   - `service.py` iş mantığını yürütür ve `repository` / `adapter` çağırır.
   - Modüller arası küresel mutable state yasaktır; paylaşılan durum `app.state` üzerinden enjekte edilir (`ScanOrchestrator`, `EventBus`).
   - Tüm veritabanı erişimi `AsyncSession` (SQLite WAL) üzerinden asenkron yapılır; JSON dosyası + SQLite ikilemi eklenmez.
3. **Katman Sınırları (Frontend):**
   - Tüm sayfalar özel URL rotasına sahiptir (`/projects/:domain/...`, `/settings/...`).
   - API çağrıları yalnızca `web/src/shared/api/client.ts` + TanStack Query hook'ları üzerinden yapılır; bileşen içinde ham `fetch` kullanılmaz.
   - `any` tipi yasaktır; backend şeması değiştiğinde `pnpm --dir web run gen:api` çalıştırılır.
   - Harici CDN (Tailwind CDN, FontAwesome CDN vb.) eklenmez; her şey Vite ile paketlenir.
4. **Kapsam Disiplini:** Bu repo saf SEO Tracker'dır. Sunucu-spesifik köprüler (Canva, TikTok, FileBrowser vb.), hardcoded IP/host yolları ve gereksiz auth katmanı eklenmez.

---

## 3. Hızlı Geliştirme Reçeteleri

### Yeni Arama Motoru Eklemek
1. `src/crawl4ai_tracker/adapters/engines/<motor>.py` oluşturun, `BaseEngine`'den türetin ve `@register_engine("<motor>")` dekoratörü ekleyin.
2. `adapters/engines/__init__.py` içinde import edin.
3. API meta uç noktası (`/api/v1/system/meta`) ve Frontend motor listesi yeni motoru otomatik alır.

### Yeni Sayfa / Modül Eklemek
1. Backend: `src/crawl4ai_tracker/modules/<isim>/` altında `schemas.py`, `service.py`, `router.py` oluşturup `main.py` içinde `/api/v1` router'ına ekleyin.
2. Kontrat üretin: `pnpm --dir web run gen:api`.
3. Frontend: `web/src/features/<isim>/` altında sayfayı oluşturun ve `web/src/app/router.tsx` içinde özel URL rotasına bağlayın.

---

## 4. AI Bilgi Kasası (`vault/`) Çalışma Protokolü

Bu depo, Obsidian uyumlu ve otomatik doğrulanan bir mühendislik hafıza kasası (`vault/`) içerir.

- **Geliştirmeden Önce (Kademeli Okuma):** Tüm kasayı okuma; önce `vault/00-Index.md` haritasına bak, yalnızca ilgili `vault/02-Modules/<modül>.md` kartını ve `vault/05-Operations/known-pitfalls.md` notunu oku.
- **Yeni Özellik / Modül:** `vault/04-Playbooks/` altındaki ilgili reçeteyi izle; mimari karar aldıysan `vault/03-Decisions/ADR-NNN-*.md` ekle.
- **Geliştirmeden Sonra (Güncelleme):** Modül davranışı değiştiyse ilgili modül kartını, yeni bir ortam/kütüphane tuzağı çözüldüyse `vault/05-Operations/known-pitfalls.md` notunu güncelle.
- **İsim Ayrımı:** `vault/` = AI/Obsidian proje bilgi kasası; `src/crawl4ai_tracker/modules/vault/` (`/settings/vault`) = şifreli Credential Vault modülüdür.

---

## 5. Doğrulama Komutları

Değişikliklerden sonra tek komutla tüm 6 doğrulama kapısının geçtiğinden emin olun:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check.ps1
```

veya ayrı ayrı:

```powershell
# Backend lint + typecheck + test + vault sync
uv run ruff check src tests scripts/check_vault.py
uv run pyright
uv run pytest -q
uv run python scripts/check_vault.py

# Frontend tip kontrolü + build
pnpm.cmd --dir web run typecheck
pnpm.cmd --dir web run build
```
