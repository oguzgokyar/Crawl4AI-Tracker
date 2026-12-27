import os
import sqlite3
import json
from datetime import datetime
from typing import List, Dict, Any, Optional

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = (
    os.environ.get("SEO_DB_PATH")
    or (os.path.join(os.environ["SEO_DATA_DIR"], "seo_tracker.db") if os.environ.get("SEO_DATA_DIR") else "")
    or os.path.join(_BASE_DIR, "seo_tracker.db")
)

class _ClosingConnection(sqlite3.Connection):
    """Context manager çıkışında bağlantıyı otomatik kapatan sqlite3.Connection alt sınıfı."""

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            return super().__exit__(exc_type, exc_val, exc_tb)
        finally:
            self.close()


def get_db_connection():
    """SQLite veritabanı bağlantısı açar ve yüksek performans için ayarları yapılandırır."""
    conn = sqlite3.connect(DB_PATH, timeout=30.0, factory=_ClosingConnection)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout = 10000;")
        conn.execute("PRAGMA synchronous = NORMAL;")
    except Exception:
        pass
    return conn

def init_db():
    """Gerekli tabloları ve indeksleri oluşturur."""
    with get_db_connection() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            domain TEXT UNIQUE NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS keywords (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            domain TEXT NOT NULL,
            keyword TEXT NOT NULL,
            is_excluded BOOLEAN DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(domain, keyword)
        );

        CREATE TABLE IF NOT EXISTS scan_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            domain TEXT NOT NULL,
            engine TEXT NOT NULL,
            device TEXT NOT NULL,
            search_type TEXT NOT NULL DEFAULT 'web',
            location TEXT DEFAULT 'tr',
            language TEXT DEFAULT 'tr',
            max_rank INTEGER DEFAULT 30,
            scanned_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS rankings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER REFERENCES scan_runs(id) ON DELETE CASCADE,
            domain TEXT NOT NULL,
            keyword TEXT NOT NULL,
            engine TEXT NOT NULL,
            device TEXT NOT NULL,
            search_type TEXT NOT NULL DEFAULT 'web',
            found BOOLEAN DEFAULT 0,
            rank INTEGER,
            prev_rank INTEGER,
            max_rank INTEGER DEFAULT 30,
            change TEXT,
            url TEXT,
            title TEXT,
            top_competitor_domain TEXT,
            top_competitor_url TEXT,
            serp_features TEXT,
            scanned_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS schedules (
            domain TEXT PRIMARY KEY,
            enabled BOOLEAN DEFAULT 1,
            engine TEXT DEFAULT 'google',
            device TEXT DEFAULT 'desktop',
            location TEXT DEFAULT 'tr',
            language TEXT DEFAULT 'tr',
            search_type TEXT DEFAULT 'web',
            interval_hours INTEGER DEFAULT 24,
            last_run DATETIME,
            next_run DATETIME,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS indexnow_keys (
            domain TEXT PRIMARY KEY,
            api_key TEXT NOT NULL,
            key_location TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS indexnow_submissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            domain TEXT NOT NULL,
            sitemap_url TEXT,
            total_urls INTEGER DEFAULT 0,
            status_code INTEGER,
            status_text TEXT,
            response_body TEXT,
            submitted_urls TEXT, -- JSON array of strings
            submitted_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS backlink_profiles (
            domain TEXT PRIMARY KEY,
            name TEXT,
            url TEXT,
            description TEXT,
            long_description TEXT,
            email TEXT,
            categories TEXT, -- comma separated or JSON
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS backlink_submissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            domain TEXT NOT NULL,
            site_name TEXT NOT NULL,
            target_url TEXT NOT NULL,
            status TEXT DEFAULT 'pending', -- success, failed, pending, captcha
            status_text TEXT,
            screenshot_path TEXT,
            response_notes TEXT,
            submitted_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS google_api_keys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            api_key TEXT NOT NULL,
            cx TEXT NOT NULL, -- Custom Search Engine ID
            daily_limit INTEGER DEFAULT 100,
            usage_today INTEGER DEFAULT 0,
            last_used_date TEXT,
            is_active BOOLEAN DEFAULT 1,
            last_error TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS vault_secrets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            provider TEXT NOT NULL,
            encrypted_payload TEXT NOT NULL,
            metadata_json TEXT DEFAULT '{}',
            status TEXT DEFAULT 'active',
            last_verified_at DATETIME,
            last_error TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS domain_integrations (
            domain TEXT PRIMARY KEY,
            gsc_vault_id INTEGER REFERENCES vault_secrets(id) ON DELETE SET NULL,
            gsc_site_url TEXT DEFAULT '',
            ga4_vault_id INTEGER REFERENCES vault_secrets(id) ON DELETE SET NULL,
            ga4_property_id TEXT DEFAULT '',
            gads_vault_id INTEGER REFERENCES vault_secrets(id) ON DELETE SET NULL,
            gads_customer_id TEXT DEFAULT '',
            gads_login_customer_id TEXT DEFAULT '',
            llm_vault_id INTEGER REFERENCES vault_secrets(id) ON DELETE SET NULL,
            llm_model TEXT DEFAULT '',
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS keyword_discoveries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            domain TEXT NOT NULL,
            keyword TEXT NOT NULL,
            source TEXT NOT NULL,
            metrics_json TEXT DEFAULT '{}',
            status TEXT DEFAULT 'candidate',
            discovered_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(domain, keyword, source)
        );

        CREATE INDEX IF NOT EXISTS idx_rankings_lookup ON rankings(domain, keyword, engine, device, search_type);
        CREATE INDEX IF NOT EXISTS idx_rankings_scanned_at ON rankings(domain, scanned_at);
        CREATE INDEX IF NOT EXISTS idx_scan_runs_domain ON scan_runs(domain, scanned_at);
        CREATE INDEX IF NOT EXISTS idx_indexnow_submissions_domain ON indexnow_submissions(domain, submitted_at);
        CREATE INDEX IF NOT EXISTS idx_backlink_submissions_domain ON backlink_submissions(domain, submitted_at);
        CREATE INDEX IF NOT EXISTS idx_vault_secrets_provider ON vault_secrets(provider);
        CREATE INDEX IF NOT EXISTS idx_kw_discoveries_domain ON keyword_discoveries(domain, source, status);
        """)
        conn.commit()

class SqliteStorage:
    """SEO Tracker için SQLite tabanlı hızlı ve güvenilir depolama sınıfı."""

    def __init__(self):
        init_db()

    def add_project(self, domain: str, initial_keywords: Optional[List[str]] = None) -> bool:
        clean_domain = domain.lower().strip().replace("https://", "").replace("http://", "").strip("/")
        with get_db_connection() as conn:
            conn.execute("INSERT OR IGNORE INTO projects (domain) VALUES (?)", (clean_domain,))
            if initial_keywords:
                for kw in initial_keywords:
                    if kw.strip():
                        conn.execute(
                            "INSERT OR IGNORE INTO keywords (domain, keyword, is_excluded) VALUES (?, ?, 0)",
                            (clean_domain, kw.strip())
                        )
            conn.commit()
        return True

    def delete_project(self, domain: str) -> bool:
        clean_domain = domain.lower().strip()
        with get_db_connection() as conn:
            conn.execute("DELETE FROM rankings WHERE domain = ?", (clean_domain,))
            conn.execute("DELETE FROM scan_runs WHERE domain = ?", (clean_domain,))
            conn.execute("DELETE FROM keywords WHERE domain = ?", (clean_domain,))
            conn.execute("DELETE FROM schedules WHERE domain = ?", (clean_domain,))
            conn.execute("DELETE FROM projects WHERE domain = ?", (clean_domain,))
            conn.commit()
        return True

    def get_all_projects(self) -> List[Dict[str, Any]]:
        with get_db_connection() as conn:
            rows = conn.execute("SELECT domain FROM projects ORDER BY domain ASC").fetchall()
            projects = []
            for r in rows:
                dom = r["domain"]
                kw_count = conn.execute("SELECT COUNT(*) as c FROM keywords WHERE domain = ? AND is_excluded = 0", (dom,)).fetchone()["c"]
                last_run = conn.execute("SELECT MAX(scanned_at) as m FROM scan_runs WHERE domain = ?", (dom,)).fetchone()["m"]
                projects.append({
                    "domain": dom,
                    "keywords_count": kw_count,
                    "last_updated": last_run or "Henüz taranmadı"
                })
            return projects

    def get_keywords(self, domain: str) -> List[str]:
        clean_domain = domain.lower().strip()
        with get_db_connection() as conn:
            rows = conn.execute(
                "SELECT keyword FROM keywords WHERE domain = ? AND is_excluded = 0 ORDER BY id ASC",
                (clean_domain,)
            ).fetchall()
            return [r["keyword"] for r in rows]

    def get_excluded_keywords(self, domain: str) -> List[str]:
        clean_domain = domain.lower().strip()
        with get_db_connection() as conn:
            rows = conn.execute(
                "SELECT keyword FROM keywords WHERE domain = ? AND is_excluded = 1 ORDER BY id ASC",
                (clean_domain,)
            ).fetchall()
            return [r["keyword"] for r in rows]

    def save_keywords(self, domain: str, keywords: List[str]) -> bool:
        clean_domain = domain.lower().strip()
        with get_db_connection() as conn:
            conn.execute("INSERT OR IGNORE INTO projects (domain) VALUES (?)", (clean_domain,))
            # Önce aktif kelimeleri temizle (excluded olanlara dokunma)
            conn.execute("DELETE FROM keywords WHERE domain = ? AND is_excluded = 0", (clean_domain,))
            for kw in keywords:
                if kw.strip():
                    conn.execute(
                        "INSERT OR REPLACE INTO keywords (domain, keyword, is_excluded) VALUES (?, ?, 0)",
                        (clean_domain, kw.strip())
                    )
            conn.commit()
        return True

    def save_excluded_keywords(self, domain: str, excluded: List[str]) -> bool:
        clean_domain = domain.lower().strip()
        with get_db_connection() as conn:
            conn.execute("DELETE FROM keywords WHERE domain = ? AND is_excluded = 1", (clean_domain,))
            for kw in excluded:
                if kw.strip():
                    conn.execute(
                        "INSERT OR REPLACE INTO keywords (domain, keyword, is_excluded) VALUES (?, ?, 1)",
                        (clean_domain, kw.strip())
                    )
            conn.commit()
        return True

    def record_scan_results(
        self,
        domain: str,
        engine: str,
        device: str,
        search_type: str,
        location: str,
        language: str,
        max_rank: int,
        results: List[Any]
    ):
        """Sonuçları scan_runs ve rankings tablolarına atomik olarak yazar."""
        clean_domain = domain.lower().strip()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        with get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO scan_runs (domain, engine, device, search_type, location, language, max_rank, scanned_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (clean_domain, engine.lower(), device.lower(), search_type.lower(), location, language, max_rank, now_str))
            run_id = cur.lastrowid

            for res in results:
                # Önceki sırayı bul
                prev_row = cur.execute("""
                    SELECT rank FROM rankings 
                    WHERE domain = ? AND keyword = ? AND engine = ? AND device = ? AND search_type = ?
                    ORDER BY id DESC LIMIT 1
                """, (clean_domain, res.keyword, engine.lower(), device.lower(), search_type.lower())).fetchone()
                
                prev_rank = prev_row["rank"] if prev_row else None
                
                # Değişim metni
                if prev_rank is None and res.rank is not None:
                    change = "🆕 YENİ"
                elif prev_rank is not None and res.rank is None:
                    change = f"❌ KAYIP (önce: {prev_rank})"
                elif prev_rank is not None and res.rank is not None:
                    diff = prev_rank - res.rank
                    if diff > 0:
                        change = f"🟢 ↑ {diff} sıra yükseldi"
                    elif diff < 0:
                        change = f"🔴 ↓ {abs(diff)} sıra düştü"
                    else:
                        change = "⚪ Değişmedi (Aynı)"
                else:
                    change = "—"

                top_comp_str = res.top_competitors[0].domain if res.top_competitors else "—"
                top_comp_url = res.top_competitors[0].url if res.top_competitors else "—"

                sf_dict = {}
                if hasattr(res, "serp_features") and res.serp_features:
                    sf = res.serp_features
                    sf_dict = {
                        "maps": sf.maps,
                        "maps_position": sf.maps_position,
                        "featured_snippet": sf.featured_snippet,
                        "images_pack": sf.images_pack,
                        "video_pack": sf.video_pack,
                        "social_profiles": sf.social_profiles,
                        "ai_overview": sf.ai_overview
                    }

                cur.execute("""
                    INSERT INTO rankings (
                        run_id, domain, keyword, engine, device, search_type, found, rank, prev_rank,
                        max_rank, change, url, title, top_competitor_domain, top_competitor_url,
                        serp_features, scanned_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    run_id, clean_domain, res.keyword, engine.lower(), device.lower(), search_type.lower(),
                    1 if res.found else 0, res.rank, prev_rank, max_rank, change, res.url, res.title,
                    top_comp_str, top_comp_url, json.dumps(sf_dict), now_str
                ))
            conn.commit()

    # =========================================================================
    # INDEXNOW PROTOKOL YÖNETİMİ METODLARI
    # =========================================================================

    def get_or_create_indexnow_key(self, domain: str) -> Dict[str, Any]:
        """Domain için kayıtlı IndexNow API anahtarını döner, yoksa 32 karakterlik hex anahtar üretir."""
        import uuid
        clean_domain = domain.lower().strip()
        with get_db_connection() as conn:
            row = conn.execute("SELECT * FROM indexnow_keys WHERE domain = ?", (clean_domain,)).fetchone()
            if row:
                return {
                    "domain": row["domain"],
                    "api_key": row["api_key"],
                    "key_location": row["key_location"] or f"https://{clean_domain}/{row['api_key']}.txt",
                    "created_at": row["created_at"]
                }
            # Yoksa yeni üret
            new_key = uuid.uuid4().hex
            key_loc = f"https://{clean_domain}/{new_key}.txt"
            conn.execute(
                "INSERT INTO indexnow_keys (domain, api_key, key_location) VALUES (?, ?, ?)",
                (clean_domain, new_key, key_loc)
            )
            conn.commit()
            return {
                "domain": clean_domain,
                "api_key": new_key,
                "key_location": key_loc,
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }

    def save_indexnow_key(self, domain: str, api_key: str, key_location: Optional[str] = None) -> bool:
        """Kullanıcının RankMath veya WordPress'ten girdiği özel IndexNow anahtarını kaydeder."""
        clean_domain = domain.lower().strip()
        clean_key = api_key.strip()
        loc = key_location.strip() if key_location else f"https://{clean_domain}/{clean_key}.txt"
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with get_db_connection() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO indexnow_keys (domain, api_key, key_location, updated_at)
                VALUES (?, ?, ?, ?)
            """, (clean_domain, clean_key, loc, now_str))
            conn.commit()
        return True

    def record_indexnow_submission(
        self,
        domain: str,
        sitemap_url: str,
        total_urls: int,
        status_code: int,
        status_text: str,
        response_body: str,
        submitted_urls: List[str]
    ) -> int:
        """Yapılan IndexNow gönderimini ve arama motorunun kabul/ret durumunu kaydeder."""
        clean_domain = domain.lower().strip()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO indexnow_submissions (
                    domain, sitemap_url, total_urls, status_code, status_text, response_body, submitted_urls, submitted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                clean_domain, sitemap_url, total_urls, status_code, status_text,
                response_body, json.dumps(submitted_urls, ensure_ascii=False), now_str
            ))
            conn.commit()
            return cur.lastrowid

    def get_indexnow_history(self, domain: str, limit: int = 50) -> List[Dict[str, Any]]:
        """Domain'e ait IndexNow gönderim geçmişini kabul durumlarıyla listeler."""
        clean_domain = domain.lower().strip()
        with get_db_connection() as conn:
            rows = conn.execute("""
                SELECT id, domain, sitemap_url, total_urls, status_code, status_text, submitted_at
                FROM indexnow_submissions
                WHERE domain = ?
                ORDER BY id DESC LIMIT ?
            """, (clean_domain, limit)).fetchall()
            return [dict(r) for r in rows]

    def get_indexnow_submission_detail(self, domain: str, submission_id: int) -> Optional[Dict[str, Any]]:
        """Tek bir IndexNow gönderiminin tam URL listesini ve arama motoru yanıtını döner."""
        clean_domain = domain.lower().strip()
        with get_db_connection() as conn:
            row = conn.execute("""
                SELECT * FROM indexnow_submissions WHERE domain = ? AND id = ?
            """, (clean_domain, submission_id)).fetchone()
            if not row:
                return None
            res = dict(row)
            try:
                res["submitted_urls"] = json.loads(res.get("submitted_urls") or "[]")
            except Exception:
                res["submitted_urls"] = []
            return res

    def delete_indexnow_submission(self, domain: str, submission_id: int) -> bool:
        """Belirli bir IndexNow gönderim kaydını siler."""
        clean_domain = domain.lower().strip()
        with get_db_connection() as conn:
            conn.execute("DELETE FROM indexnow_submissions WHERE domain = ? AND id = ?", (clean_domain, submission_id))
            conn.commit()
        return True

    # =========================================================================
    # BACKLINK PILOT PROTOKOL YÖNETİMİ METODLARI
    # =========================================================================

    def get_or_create_backlink_profile(self, domain: str) -> Dict[str, Any]:
        """Domain için kayıtlı ürün/firma backlink profilini döner veya varsayılan oluşturur."""
        clean_domain = domain.lower().strip()
        with get_db_connection() as conn:
            row = conn.execute("SELECT * FROM backlink_profiles WHERE domain = ?", (clean_domain,)).fetchone()
            if row:
                res = dict(row)
                try:
                    res["categories"] = json.loads(res.get("categories") or "[]")
                except Exception:
                    res["categories"] = [c.strip() for c in (res.get("categories") or "").split(",") if c.strip()]
                return res
            
            # Yoksa akıllı varsayılanlar üret
            name = clean_domain.split(".")[0].capitalize()
            default_profile = {
                "domain": clean_domain,
                "name": name,
                "url": f"https://{clean_domain}",
                "description": f"{name} resmi web sitesi ve kurumsal hizmetleri.",
                "long_description": f"{name}, sektöründe kaliteli çözümler ve müşteri odaklı profesyonel hizmetler sunan lider bir kuruluştur.",
                "email": f"info@{clean_domain}",
                "categories": ["business", "services", "corporate"]
            }
            conn.execute("""
                INSERT INTO backlink_profiles (domain, name, url, description, long_description, email, categories)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                clean_domain, default_profile["name"], default_profile["url"],
                default_profile["description"], default_profile["long_description"],
                default_profile["email"], json.dumps(default_profile["categories"], ensure_ascii=False)
            ))
            conn.commit()
            return default_profile

    def save_backlink_profile(self, domain: str, profile_dict: Dict[str, Any]) -> bool:
        """Domain için ürün/firma backlink profilini günceller."""
        clean_domain = domain.lower().strip()
        cats = profile_dict.get("categories", [])
        cats_json = json.dumps(cats, ensure_ascii=False) if isinstance(cats, list) else str(cats)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        with get_db_connection() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO backlink_profiles (domain, name, url, description, long_description, email, categories, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                clean_domain,
                profile_dict.get("name", ""),
                profile_dict.get("url", f"https://{clean_domain}"),
                profile_dict.get("description", ""),
                profile_dict.get("long_description", ""),
                profile_dict.get("email", ""),
                cats_json,
                now_str
            ))
            conn.commit()
        return True

    def record_backlink_submission(
        self,
        domain: str,
        site_name: str,
        target_url: str,
        status: str,
        status_text: str,
        screenshot_path: Optional[str] = None,
        response_notes: Optional[str] = None
    ) -> int:
        """Yapılan bir backlink başvurusunu veritabanına kaydeder."""
        clean_domain = domain.lower().strip()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        with get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO backlink_submissions (
                    domain, site_name, target_url, status, status_text, screenshot_path, response_notes, submitted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                clean_domain, site_name, target_url, status, status_text, screenshot_path, response_notes, now_str
            ))
            conn.commit()
            return cur.lastrowid

    def get_backlink_history(self, domain: str, limit: int = 50) -> List[Dict[str, Any]]:
        """Domain için yapılan tüm backlink başvuru geçmişini döner."""
        clean_domain = domain.lower().strip()
        with get_db_connection() as conn:
            rows = conn.execute("""
                SELECT * FROM backlink_submissions
                WHERE domain = ?
                ORDER BY id DESC LIMIT ?
            """, (clean_domain, limit)).fetchall()
            return [dict(r) for r in rows]

    def delete_backlink_submission(self, domain: str, submission_id: int) -> bool:
        """Tek bir backlink gönderim kaydını siler."""
        clean_domain = domain.lower().strip()
        with get_db_connection() as conn:
            conn.execute("DELETE FROM backlink_submissions WHERE domain = ? AND id = ?", (clean_domain, submission_id))
            conn.commit()
        return True

    # =========================================================================
    # GOOGLE CUSTOM SEARCH API HAVUZU YÖNETİMİ
    # =========================================================================

    def list_google_api_keys(self) -> List[Dict[str, Any]]:
        """Tüm Google API anahtarlarını kullanım istatistikleriyle listeler."""
        today_str = datetime.now().strftime("%Y-%m-%d")
        with get_db_connection() as conn:
            # Yeni güne geçildiyse usage_today değerini sıfırla
            conn.execute("""
                UPDATE google_api_keys 
                SET usage_today = 0, last_used_date = ?
                WHERE last_used_date IS NULL OR last_used_date != ?
            """, (today_str, today_str))
            conn.commit()

            rows = conn.execute("""
                SELECT id, name, api_key, cx, daily_limit, usage_today, last_used_date, is_active, last_error, created_at
                FROM google_api_keys
                ORDER BY id ASC
            """).fetchall()
            return [dict(r) for r in rows]

    def add_google_api_key(self, name: str, api_key: str, cx: str, daily_limit: int = 100) -> int:
        """Yeni bir Google Custom Search API anahtarı ekler."""
        today_str = datetime.now().strftime("%Y-%m-%d")
        with get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO google_api_keys (name, api_key, cx, daily_limit, usage_today, last_used_date, is_active)
                VALUES (?, ?, ?, ?, 0, ?, 1)
            """, (name.strip(), api_key.strip(), cx.strip(), daily_limit, today_str))
            conn.commit()
            return cur.lastrowid

    def update_google_api_key(self, key_id: int, name: str, api_key: str, cx: str, is_active: bool) -> bool:
        """Mevcut bir Google API anahtarını günceller."""
        with get_db_connection() as conn:
            conn.execute("""
                UPDATE google_api_keys
                SET name = ?, api_key = ?, cx = ?, is_active = ?
                WHERE id = ?
            """, (name.strip(), api_key.strip(), cx.strip(), 1 if is_active else 0, key_id))
            conn.commit()
            return True

    def delete_google_api_key(self, key_id: int) -> bool:
        """Google API anahtarını siler."""
        with get_db_connection() as conn:
            conn.execute("DELETE FROM google_api_keys WHERE id = ?", (key_id,))
            conn.commit()
            return True

    def get_next_available_google_key(self) -> Optional[Dict[str, Any]]:
        """Kotası dolmamış ve aktif olan sıradaki Google API anahtarını döner."""
        today_str = datetime.now().strftime("%Y-%m-%d")
        with get_db_connection() as conn:
            # Önce gün değişimini kontrol et
            conn.execute("""
                UPDATE google_api_keys 
                SET usage_today = 0, last_used_date = ?
                WHERE last_used_date IS NULL OR last_used_date != ?
            """, (today_str, today_str))
            conn.commit()

            # En az kullanılmış ve kotası dolmamış aktif anahtarı seç
            row = conn.execute("""
                SELECT * FROM google_api_keys
                WHERE is_active = 1 AND usage_today < daily_limit
                ORDER BY usage_today ASC, id ASC
                LIMIT 1
            """).fetchone()
            return dict(row) if row else None

    def increment_google_key_usage(self, key_id: int, count: int = 1, error_msg: Optional[str] = None):
        """API kullanım sayacını artırır veya hata durumunu kaydeder."""
        today_str = datetime.now().strftime("%Y-%m-%d")
        with get_db_connection() as conn:
            if error_msg:
                conn.execute("""
                    UPDATE google_api_keys
                    SET usage_today = usage_today + ?, last_used_date = ?, last_error = ?
                    WHERE id = ?
                """, (count, today_str, error_msg, key_id))
            else:
                conn.execute("""
                    UPDATE google_api_keys
                    SET usage_today = usage_today + ?, last_used_date = ?, last_error = NULL
                    WHERE id = ?
                """, (count, today_str, key_id))
            conn.commit()

    # =========================================================================
    # VAULT (ŞİFRELİ KİMLİK BİLGİSİ KASASI) & ENTEGRASYONLAR
    # =========================================================================

    def list_vault_secrets_raw(self, provider: Optional[str] = None) -> List[Dict[str, Any]]:
        """Vault kayıtlarını ham (şifreli payload ile) listeler."""
        with get_db_connection() as conn:
            if provider:
                rows = conn.execute(
                    "SELECT * FROM vault_secrets WHERE provider = ? ORDER BY id DESC",
                    (provider.strip().lower(),)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM vault_secrets ORDER BY id DESC").fetchall()
            return [dict(r) for r in rows]

    def get_vault_secret_raw(self, secret_id: int) -> Optional[Dict[str, Any]]:
        """Tek bir vault kaydını döndürür."""
        with get_db_connection() as conn:
            row = conn.execute("SELECT * FROM vault_secrets WHERE id = ?", (secret_id,)).fetchone()
            return dict(row) if row else None

    def insert_vault_secret(
        self,
        name: str,
        provider: str,
        encrypted_payload: str,
        metadata_json: str = "{}",
        status: str = "active"
    ) -> int:
        """Yeni vault kaydı oluşturur."""
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO vault_secrets (name, provider, encrypted_payload, metadata_json, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (name.strip(), provider.strip().lower(), encrypted_payload, metadata_json, status, now_str, now_str))
            conn.commit()
            return cur.lastrowid

    def update_vault_secret_row(
        self,
        secret_id: int,
        name: Optional[str] = None,
        encrypted_payload: Optional[str] = None,
        metadata_json: Optional[str] = None,
        status: Optional[str] = None,
        last_verified_at: Optional[str] = None,
        last_error: Optional[str] = None,
        clear_error: bool = False
    ) -> bool:
        """Mevcut vault kaydını günceller."""
        fields = []
        values: List[Any] = []
        if name is not None:
            fields.append("name = ?")
            values.append(name.strip())
        if encrypted_payload is not None:
            fields.append("encrypted_payload = ?")
            values.append(encrypted_payload)
        if metadata_json is not None:
            fields.append("metadata_json = ?")
            values.append(metadata_json)
        if status is not None:
            fields.append("status = ?")
            values.append(status)
        if last_verified_at is not None:
            fields.append("last_verified_at = ?")
            values.append(last_verified_at)
        if clear_error:
            fields.append("last_error = NULL")
        elif last_error is not None:
            fields.append("last_error = ?")
            values.append(last_error)

        if not fields:
            return False

        fields.append("updated_at = ?")
        values.append(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        values.append(secret_id)

        with get_db_connection() as conn:
            conn.execute(f"UPDATE vault_secrets SET {', '.join(fields)} WHERE id = ?", values)
            conn.commit()
            return True

    def delete_vault_secret_row(self, secret_id: int) -> bool:
        """Vault kaydını siler ve domain entegrasyon referanslarını temizler."""
        with get_db_connection() as conn:
            conn.execute("UPDATE domain_integrations SET gsc_vault_id = NULL WHERE gsc_vault_id = ?", (secret_id,))
            conn.execute("UPDATE domain_integrations SET ga4_vault_id = NULL WHERE ga4_vault_id = ?", (secret_id,))
            conn.execute("UPDATE domain_integrations SET gads_vault_id = NULL WHERE gads_vault_id = ?", (secret_id,))
            conn.execute("UPDATE domain_integrations SET llm_vault_id = NULL WHERE llm_vault_id = ?", (secret_id,))
            cur = conn.execute("DELETE FROM vault_secrets WHERE id = ?", (secret_id,))
            conn.commit()
            return cur.rowcount > 0

    def get_domain_integration(self, domain: str) -> Dict[str, Any]:
        """Alan adına bağlı GSC, GA4, Google Ads ve LLM ayarlarını döner."""
        clean_domain = domain.lower().strip()
        with get_db_connection() as conn:
            row = conn.execute("SELECT * FROM domain_integrations WHERE domain = ?", (clean_domain,)).fetchone()
            if row:
                return dict(row)
        return {
            "domain": clean_domain,
            "gsc_vault_id": None,
            "gsc_site_url": "",
            "ga4_vault_id": None,
            "ga4_property_id": "",
            "gads_vault_id": None,
            "gads_customer_id": "",
            "gads_login_customer_id": "",
            "llm_vault_id": None,
            "llm_model": "",
            "updated_at": None,
        }

    def save_domain_integration(self, domain: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """Alan adı entegrasyon eşleştirmelerini kaydeder."""
        clean_domain = domain.lower().strip()
        current = self.get_domain_integration(clean_domain)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        def _opt_int(val):
            if val in (None, "", 0, "0"):
                return None
            return int(val)

        merged = {
            "gsc_vault_id": _opt_int(data.get("gsc_vault_id")) if "gsc_vault_id" in data else current["gsc_vault_id"],
            "gsc_site_url": (data.get("gsc_site_url") if "gsc_site_url" in data else current["gsc_site_url"] or "").strip(),
            "ga4_vault_id": _opt_int(data.get("ga4_vault_id")) if "ga4_vault_id" in data else current["ga4_vault_id"],
            "ga4_property_id": (data.get("ga4_property_id") if "ga4_property_id" in data else current["ga4_property_id"] or "").strip(),
            "gads_vault_id": _opt_int(data.get("gads_vault_id")) if "gads_vault_id" in data else current["gads_vault_id"],
            "gads_customer_id": (data.get("gads_customer_id") if "gads_customer_id" in data else current["gads_customer_id"] or "").strip(),
            "gads_login_customer_id": (data.get("gads_login_customer_id") if "gads_login_customer_id" in data else current["gads_login_customer_id"] or "").strip(),
            "llm_vault_id": _opt_int(data.get("llm_vault_id")) if "llm_vault_id" in data else current["llm_vault_id"],
            "llm_model": (data.get("llm_model") if "llm_model" in data else current["llm_model"] or "").strip(),
        }

        with get_db_connection() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO domain_integrations (
                    domain, gsc_vault_id, gsc_site_url, ga4_vault_id, ga4_property_id,
                    gads_vault_id, gads_customer_id, gads_login_customer_id,
                    llm_vault_id, llm_model, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                clean_domain,
                merged["gsc_vault_id"],
                merged["gsc_site_url"],
                merged["ga4_vault_id"],
                merged["ga4_property_id"],
                merged["gads_vault_id"],
                merged["gads_customer_id"],
                merged["gads_login_customer_id"],
                merged["llm_vault_id"],
                merged["llm_model"],
                now_str,
            ))
            conn.commit()
        return self.get_domain_integration(clean_domain)

    # =========================================================================
    # ANAHTAR KELİME KEŞİF ADAY HAVUZU (DISCOVERIES)
    # =========================================================================

    def save_keyword_discoveries(self, domain: str, source: str, items: List[Dict[str, Any]]) -> int:
        """Keşfedilen anahtar kelime adaylarını domain+source bazında kaydeder/günceller."""
        clean_domain = domain.lower().strip()
        clean_source = source.lower().strip()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        saved = 0
        with get_db_connection() as conn:
            for item in items:
                kw = (item.get("keyword") or "").strip()
                if not kw:
                    continue
                metrics = item.get("metrics") or {
                    k: v for k, v in item.items() if k not in ("keyword", "source", "status")
                }
                metrics_json = json.dumps(metrics, ensure_ascii=False)
                existing = conn.execute(
                    "SELECT id, status FROM keyword_discoveries WHERE domain = ? AND keyword = ? AND source = ?",
                    (clean_domain, kw, clean_source)
                ).fetchone()
                if existing:
                    conn.execute(
                        "UPDATE keyword_discoveries SET metrics_json = ?, discovered_at = ? WHERE id = ?",
                        (metrics_json, now_str, existing["id"])
                    )
                else:
                    conn.execute("""
                        INSERT INTO keyword_discoveries (domain, keyword, source, metrics_json, status, discovered_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (clean_domain, kw, clean_source, metrics_json, item.get("status", "candidate"), now_str))
                saved += 1
            conn.commit()
        return saved

    def list_keyword_discoveries(
        self,
        domain: str,
        source: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 1000
    ) -> List[Dict[str, Any]]:
        """Domain için keşfedilmiş aday kelimeleri listeler."""
        clean_domain = domain.lower().strip()
        clauses = ["domain = ?"]
        params: List[Any] = [clean_domain]
        if source and source != "all":
            clauses.append("source = ?")
            params.append(source.lower().strip())
        if status and status != "all":
            clauses.append("status = ?")
            params.append(status.lower().strip())
        params.append(limit)
        sql = f"""
            SELECT id, domain, keyword, source, metrics_json, status, discovered_at
            FROM keyword_discoveries
            WHERE {' AND '.join(clauses)}
            ORDER BY discovered_at DESC, id DESC
            LIMIT ?
        """
        with get_db_connection() as conn:
            rows = conn.execute(sql, params).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                try:
                    d["metrics"] = json.loads(d.pop("metrics_json") or "{}")
                except Exception:
                    d["metrics"] = {}
                out.append(d)
            return out

    def update_keyword_discovery_status(self, domain: str, keywords: List[str], status: str) -> int:
        """Belirtilen aday kelimelerin durumunu ('added', 'ignored', 'candidate') günceller."""
        clean_domain = domain.lower().strip()
        cleaned = [k.strip() for k in keywords if k and k.strip()]
        if not cleaned:
            return 0
        with get_db_connection() as conn:
            placeholders = ",".join("?" for _ in cleaned)
            cur = conn.execute(
                f"UPDATE keyword_discoveries SET status = ? WHERE domain = ? AND keyword IN ({placeholders})",
                [status, clean_domain, *cleaned]
            )
            conn.commit()
            return cur.rowcount

    def clear_keyword_discoveries(self, domain: str, source: Optional[str] = None) -> int:
        """Domain için aday kelime önbelleğini temizler."""
        clean_domain = domain.lower().strip()
        with get_db_connection() as conn:
            if source and source != "all":
                cur = conn.execute(
                    "DELETE FROM keyword_discoveries WHERE domain = ? AND source = ?",
                    (clean_domain, source.lower().strip())
                )
            else:
                cur = conn.execute("DELETE FROM keyword_discoveries WHERE domain = ?", (clean_domain,))
            conn.commit()
            return cur.rowcount

# Singleton örnek
sqlite_storage = SqliteStorage()
