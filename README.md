# Crawl4AI Tracker

Google, Bing, Yandex ve DuckDuckGo için Python tabanlı SEO sıralama takip aracı.
Tüm aramalar **[Crawl4AI](https://github.com/unclecode/crawl4ai)** ile, **Playwright**'ın yönettiği **Chromium** üzerinden yapılır.

## Özellikler

- AioHTTP web paneli ve canlı tarama durum akışı (WebSocket)
- Masaüstü / mobil sıralama takibi
- Web, görsel, video ve alışveriş arama kanalları
- Alan adı ve anahtar kelime havuzu yönetimi
- Saat dilimi ve çalışma penceresi destekli zamanlayıcı
- SQLite tabanlı kayıt ve geçmiş raporlar
- IndexNow gönderimleri ve Backlink Pilot modülleri
- noVNC / CDP üzerinden manuel Google CAPTCHA çözümü (sunucu modu)

## Teknoloji ve tarayıcı entegrasyonu

| Bileşen | Sürüm | Görev |
|---|---|---|
| Crawl4AI | `>=0.9.3,<0.10` | Arama sonucu sayfalarını tarayıcıyla açar, HTML'i çıkarır |
| Playwright | `>=1.62,<1.63` | Chromium'u başlatır ve yönetir |
| Chromium | Playwright 1.62 build'i (`chromium-1234`) | Headless tarayıcı. `python -m playwright install chromium` ile kurulur |
| aiohttp | `>=3.9` | Web paneli |

Playwright minör sürümde sabitlenmiştir, çünkü her Playwright sürümü belirli bir Chromium build'i bekler.

### İki çalışma modu (otomatik seçilir)

| | **Gömülü mod** (GitHub kurulumları, Docker, Windows/macOS) | **Sunucu modu** (ortak tarayıcı altyapısı olan host) |
|---|---|---|
| Ne zaman | `browser_lifecycle.py` bulunamazsa | `SEO_SHARED_SCRIPTS_DIR` (varsayılan `/opt/data/scripts`) içinde `browser_lifecycle.py` varsa |
| Chromium | Projenin kendi Playwright Chromium'u (Crawl4AI başlatır, tarama bitince kapatır) | Projeler arasında paylaşılan Chromium (`/opt/data/browsers`, CDP `:9223`) |
| Google | Headless + kalıcı profil (`$SEO_DATA_DIR/chrome_profile_seo`) | Paylaşılan CDP tarayıcısı + noVNC ile CAPTCHA çözümü |
| Ek gereksinim | Yok | Host'taki ortak tarayıcı servisleri |

Modu zorlamak için: `SEO_BROWSER_MODE=embedded` veya `SEO_BROWSER_MODE=server`. Seçim mantığı: [`browser_runtime.py`](browser_runtime.py).

## Kurulum

> Klasör adı **`seo_rank_tracker`** olmalıdır (Python paket adı). Clone komutlarında bunu belirtin.

### 1) Docker (önerilen, her platform)

```bash
git clone https://github.com/oguzgokyar/Crawl4AI-Tracker.git seo_rank_tracker
cd seo_rank_tracker
cp .env.example .env        # isteğe bağlı
docker compose up -d --build
```

Panel: http://localhost:8080. Veriler (DB, raporlar, profil) `./data` klasöründe kalır.
İmaj, `mcr.microsoft.com/playwright/python:v1.62.0-noble` tabanını kullanır: Chromium ve gereken sistem kütüphaneleri içinde gelir.

### 2) Linux / macOS

```bash
git clone https://github.com/oguzgokyar/Crawl4AI-Tracker.git seo_rank_tracker
cd seo_rank_tracker
./scripts/install.sh          # venv + requirements + Playwright Chromium + crawl4ai-setup + doctor
./run.sh                      # http://localhost:8080
```

`install.sh`, Linux'ta Chromium'un sistem kütüphanelerini de kurar (`playwright install --with-deps chromium`; root veya sudo ister). Kütüphaneler zaten kuruluysa ya da sudo yoksa: `./scripts/install.sh --no-deps`.

### 3) Windows (PowerShell)

```powershell
git clone https://github.com/oguzgokyar/Crawl4AI-Tracker.git seo_rank_tracker
cd seo_rank_tracker
powershell -ExecutionPolicy Bypass -File scripts\install.ps1
cd ..; .\seo_rank_tracker\.venv\Scripts\python.exe -m seo_rank_tracker.dashboard 8080
```

### Elle kurulum (adım adım)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m playwright install --with-deps chromium   # Chromium + sistem kütüphaneleri
crawl4ai-setup                                       # Crawl4AI kurulum sonrası ayarları
cd .. && python -m seo_rank_tracker.doctor           # sağlık kontrolü
python -m seo_rank_tracker.dashboard 8080
```

## Sağlık kontrolü

```bash
cd ..   # seo_rank_tracker klasörünün üstü
python -m seo_rank_tracker.doctor          # paketler + Chromium + gerçek headless tarama
python -m seo_rank_tracker.doctor --quick  # yalnızca paket ve Chromium varlığı
```

Örnek çıktı:

```
✅ Tarayıcı modu: embedded (profil: .../seo_rank_tracker/data/chrome_profile_seo)
✅ crawl4ai 0.9.3
✅ playwright 1.62.0
✅ Chromium: ~/.cache/ms-playwright/chromium-1234
✅ Crawl4AI + Chromium gerçek tarama (example.com)
✅ Kurulum sağlıklı.
```

Çıkış kodu 0 ise kurulum sağlıklıdır. Docker `HEALTHCHECK` ve GitHub Actions da bu kontrolü kullanır.

## Ortam değişkenleri

Tümü isteğe bağlıdır. Şablon: [`.env.example`](.env.example).

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `SEO_BROWSER_MODE` | otomatik | `embedded` / `server` |
| `SEO_DATA_DIR` | `./data` | Gömülü modda Chromium profili |
| `PLAYWRIGHT_BROWSERS_PATH` | Playwright önbelleği | Özel Chromium dizini (doğru build yoksa yok sayılır) |
| `SEO_SHARED_SCRIPTS_DIR` | `/opt/data/scripts` | Sunucu modu: ortak `browser_lifecycle.py` konumu |
| `SEO_SHARED_BROWSERS_DIR` | `/opt/data/browsers` | Sunucu modu: ortak Playwright tarayıcıları |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USERS` | — | CAPTCHA bildirimleri |

## Kullanım

- Web paneli: `python -m seo_rank_tracker.dashboard 8080` (veya `./run.sh`)
- Komut satırı: `python -m seo_rank_tracker.main --help`
- Testler: `pip install -r requirements-dev.txt && python -m pytest -q tests/test_browser_runtime.py`

## Sorun giderme

| Belirti | Çözüm |
|---|---|
| `Chromium bulunamadı` | `python -m playwright install chromium` |
| `error while loading shared libraries` / tarayıcı açılmıyor (Linux) | `sudo python -m playwright install-deps chromium` |
| Docker'da Chromium çöküyor | `shm_size: 1gb` (compose'ta hazır) |
| `No module named seo_rank_tracker` | Klasör adını `seo_rank_tracker` yapın ve komutları onun **üst** klasöründen çalıştırın |
| Google sonuçları `⛔ CAPTCHA` | Gömülü modda Google bot koruması tetiklenebilir. Daha düşük hız/aralık kullanın veya Bing/Yandex/DuckDuckGo ile tarayın. Sunucu modunda noVNC ile çözülür |

## Güvenlik ve kapsam

Aşağıdakiler bilerek sürüm kontrolü dışında tutulur:

- SSH private key'leri, `.env`, bridge secret ve kimlik bilgileri
- SQLite veritabanları, oturum / çerez dosyaları
- Müşteri raporları, sıralama geçmişi, anahtar kelimeler ve proje zamanlamaları
- Tarayıcı profilleri (`data/`, `chrome_profile*`), yedekler ve günlükler

`host_bridges.py` ve `proxies_and_tools.py` içindeki bazı panel köprüleri (Canva, TikTok, dosya yöneticisi vb.) yalnızca kaynak sunucudaki servislerle çalışır. Başka kurulumlarda bu sekmeler işlevsizdir, ancak sıralama takibini etkilemez. Paneli internete açmadan önce kimlik doğrulama ve erişim kontrolü ekleyin.
