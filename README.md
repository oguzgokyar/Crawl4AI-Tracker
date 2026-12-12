# Crawl4AI Tracker

Google, Bing, Yandex ve DuckDuckGo için Python tabanlı SEO sıralama takip aracı.

## Özellikler

- AioHTTP web paneli ve canlı tarama durum akışı
- Masaüstü / mobil sıralama takibi
- Web, görsel, video ve alışveriş arama kanalları
- Alan adı ve anahtar kelime havuzu yönetimi
- Saat dilimi ve çalışma penceresi destekli zamanlayıcı
- SQLite tabanlı kayıt ve geçmiş raporlar
- IndexNow gönderimleri ve Backlink Pilot modülleri
- noVNC / CDP üzerinden manuel CAPTCHA çözümü entegrasyonu

## Bu depo hakkında

Bu depo, mevcut sunucuda kullanılan uygulamanın kaynak kodunu içerir. Henüz bağımsız, taşınabilir bir kurulum paketi değildir: bazı modüller `/opt/data` altındaki harici yardımcı betiklere, tarayıcı yaşam döngüsü yöneticisine ve sunucu servislerine bağlıdır. Kaynaklarda sabit sunucu yolları bulunur. Yeni bir sunucuda çalıştırmadan önce bu bağımlılıkların uyarlanması gerekir.

Python kaynaklarında kullanılan başlıca üçüncü taraf kütüphaneler arasında `aiohttp`, `crawl4ai`, `playwright`, `beautifulsoup4` ve `rich` bulunur. Depo, doğrulanmış sürüm kilidi veya eksiksiz bağımlılık manifesti içermez.

## Mevcut sunucudaki giriş noktaları

- Web paneli: `dashboard.py` (port argümanı: `8080`)
- Komut satırı: `main.py` (`--help` ile parametreler)
- Testler: `tests/`

Bazı testler de mevcut sunucunun mutlak dosya yollarını kullanır. Testleri veya uygulamayı başka ortamda çalıştırmak için yol ve servis bağımlılıklarını inceleyin.

## Güvenlik ve kapsam

Aşağıdakiler bilerek sürüm kontrolü dışında tutulur:

- SSH private key'leri, `.env`, bridge secret ve kimlik bilgileri
- SQLite veritabanları, oturum / çerez dosyaları
- Müşteri raporları, sıralama geçmişi, anahtar kelimeler ve proje zamanlamaları
- Tarayıcı profilleri, yedekler ve günlükler

Sunucuya özel entegrasyonları internete açmadan önce kimlik doğrulama, erişim kontrolü ve sabit yolları ayrıca denetleyin.
