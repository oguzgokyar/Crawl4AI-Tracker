"""
SEO Rank Tracker - Depolama, Geçmiş Karşılaştırma ve Takip Tablosu Oluşturucu
"""

import os
import re
import json
import csv
try:
    import fcntl
except ImportError:
    fcntl = None
import tempfile
import uuid
from contextlib import contextmanager

from datetime import datetime
from typing import List, Dict, Any, Optional

from .config import DEFAULT_MAX_RESULTS
from .engines.base import KeywordRankResult
from .db_storage import sqlite_storage
from .scheduling import DEFAULTS, UTC, normalize_settings, next_due, parse_timestamp, in_window, next_window, slot_still_open

_PROJECT_DIR = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
_DEFAULT_REPORTS_DIR = (
    os.environ.get("SEO_REPORTS_DIR")
    or (os.path.join(os.environ["SEO_DATA_DIR"], "reports") if os.environ.get("SEO_DATA_DIR") else "")
    or os.path.join(_PROJECT_DIR, "reports")
)


def _flock(file_obj, blocking: bool = True) -> None:
    if fcntl is not None:
        flags = fcntl.LOCK_EX if blocking else (fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(file_obj, flags)
        return
    if os.name == "nt":
        import msvcrt
        file_obj.seek(0)
        mode = msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK
        try:
            msvcrt.locking(file_obj.fileno(), mode, 1)
        except OSError as exc:
            raise BlockingIOError(str(exc)) from exc


def _funlock(file_obj) -> None:
    if fcntl is not None:
        try:
            fcntl.flock(file_obj, fcntl.LOCK_UN)
        except OSError:
            pass
        return
    if os.name == "nt":
        import msvcrt
        try:
            file_obj.seek(0)
            msvcrt.locking(file_obj.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass


class StorageManager:
    def __init__(self, base_dir: str = _DEFAULT_REPORTS_DIR):
        self.base_dir = base_dir

    def _sanitize_domain(self, domain: str) -> str:
        domain = domain.lower().replace("https://", "").replace("http://", "").replace("www.", "")
        domain = domain.split("/")[0].strip()
        # Güvenli dosya adı oluştur
        return re.sub(r"[^a-z0-9_\-\.]", "_", domain)

    def get_domain_dir(self, domain: str) -> str:
        clean_name = self._sanitize_domain(domain)
        path = os.path.join(self.base_dir, clean_name)
        os.makedirs(path, exist_ok=True)
        return path

    def create_project(self, domain: str, initial_keywords: Optional[List[str]] = None) -> Dict[str, Any]:
        """Yeni bir SEO projesi (alan adı) oluşturur ve varsayılan yapılandırmasını hazırlar."""
        clean_domain = self._sanitize_domain(domain)
        if not clean_domain:
            raise ValueError("Geçersiz alan adı formatı")

        sqlite_storage.add_project(clean_domain, initial_keywords)
        domain_dir = self.get_domain_dir(clean_domain)
        
        # 1. Anahtar kelimeleri kaydet
        kws = initial_keywords if initial_keywords else []
        self.save_keywords(clean_domain, kws)
        
        # 2. Varsayılan zamanlayıcıyı başlat
        self.save_schedule(clean_domain, {
            "domain": clean_domain,
            "enabled": False,
            "interval_hours": 24,
            "engine": "google"
        })

        # 3. Boş başlangıç sıralama yapısını oluştur (varsa ezme)
        curr_json = os.path.join(domain_dir, "current_rankings.json")
        if not os.path.exists(curr_json):
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            initial_payload = {
                "domain": clean_domain,
                "engine": "google",
                "device": "desktop",
                "location": "tr",
                "language": "tr",
                "last_updated": now_str,
                "rankings": [
                    {
                        "keyword": k,
                        "engine": "google",
                        "device": "desktop",
                        "found": False,
                        "rank": None,
                        "prev_rank": None,
                        "change": "—",
                        "url": None,
                        "title": None,
                        "top_competitor_domain": "—",
                        "top_competitor_url": "—",
                        "checked_at": "—",
                        "matrix": {}
                    } for k in kws
                ]
            }
            with open(curr_json, "w", encoding="utf-8") as f:
                json.dump(initial_payload, f, ensure_ascii=False, indent=2)

        return {
            "domain": clean_domain,
            "keywords_count": len(kws),
            "dir": domain_dir
        }

    def delete_project(self, domain: str) -> bool:
        """Bir projeyi ve ilişkili tüm raporlarını siler."""
        clean_domain = self._sanitize_domain(domain)
        sqlite_storage.delete_project(clean_domain)
        domain_dir = os.path.join(self.base_dir, clean_domain)
        if os.path.exists(domain_dir) and os.path.isdir(domain_dir):
            import shutil
            shutil.rmtree(domain_dir, ignore_errors=True)
            return True
        return False


    def get_aggregated_matrix_for_domain(self, domain: str) -> Dict[str, Dict[str, Any]]:
        """Domain'e ait tüm geçmiş dosyalardan anahtar kelime bazlı (motor_cihaz) matrisini derler."""
        domain_dir = self.get_domain_dir(domain)
        if not os.path.exists(domain_dir):
            return {}
        
        matrix_map = {}
        history_files = sorted([
            f for f in os.listdir(domain_dir)
            if f.startswith("history_") and f.endswith(".json")
        ])
        
        for fname in history_files:
            fpath = os.path.join(domain_dir, fname)
            try:
                with open(fpath, "r", encoding="utf-8") as fp:
                    hdata = json.load(fp)
                    eng = hdata.get("engine", "google").lower()
                    dev = hdata.get("device", "desktop").lower()
                    st = hdata.get("search_type", "web").lower()
                    dt = hdata.get("last_updated", "")
                    combo_key = f"{eng}_{dev}_{st}"
                    legacy_key = f"{eng}_{dev}"
                    
                    for r in hdata.get("rankings", []):
                        kw = r.get("keyword")
                        if not kw:
                            continue
                        if kw not in matrix_map:
                            matrix_map[kw] = {}
                        entry = {
                            "engine": eng,
                            "device": dev,
                            "search_type": st,
                            "rank": r.get("rank"),
                            "max_rank": r.get("max_rank", hdata.get("max_rank", 30)),
                            "found": r.get("found", r.get("rank") is not None),
                            "change": r.get("change", "—"),
                            "url": r.get("url"),
                            "top_competitor_domain": r.get("top_competitor_domain", "—"),
                            "top_competitor_url": r.get("top_competitor_url", "—"),
                            "checked_at": r.get("checked_at", dt)
                        }
                        matrix_map[kw][combo_key] = entry
                        if st == "web":
                            matrix_map[kw][legacy_key] = entry
            except Exception:
                pass
        return matrix_map

    def load_previous_data(self, domain: str, engine: Optional[str] = None, search_type: str = "web") -> Dict[str, Any]:
        """Domain'e ait en son kaydedilmiş sıralama verisini yükler. Motor ve arama tipi (web/images/videos) önceliklidir."""
        domain_dir = self.get_domain_dir(domain)
        st_clean = (search_type or "web").lower()
        
        current_json_path = os.path.join(domain_dir, f"current_rankings_{st_clean}.json" if st_clean != "web" else "current_rankings.json")
        if engine and engine != "all":
            engine_specific_path = os.path.join(domain_dir, f"rankings_{engine.lower()}_{st_clean}.json" if st_clean != "web" else f"rankings_{engine.lower()}.json")
            if os.path.exists(engine_specific_path):
                current_json_path = engine_specific_path
            elif st_clean == "web":
                old_path = os.path.join(domain_dir, f"rankings_{engine.lower()}.json")
                if os.path.exists(old_path):
                    current_json_path = old_path

        data = {}
        if os.path.exists(current_json_path):
            try:
                with open(current_json_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                data = {}
        elif st_clean != "web":
            # Dikey dosya henüz yoksa ana dosyadan filtreleyerek getir
            main_path = os.path.join(domain_dir, "current_rankings.json")
            if os.path.exists(main_path):
                try:
                    with open(main_path, "r", encoding="utf-8") as f:
                        main_data = json.load(f)
                    filtered_rankings = [
                        r for r in main_data.get("rankings", [])
                        if r.get("search_type") == st_clean
                    ]
                    data = dict(main_data)
                    data["rankings"] = filtered_rankings
                except Exception:
                    data = {}
        
        # Geçmiş taramalardan motor ve cihaz bazlı matrisi çek
        matrix_map = self.get_aggregated_matrix_for_domain(domain)
        
        if not data and matrix_map:
            data = {
                "domain": domain,
                "engine": "all",
                "device": "all",
                "location": "tr",
                "language": "tr",
                "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "rankings": []
            }
            
        rankings = data.get("rankings", [])
        existing_kws = {item.get("keyword"): item for item in rankings if item.get("keyword")}
        
        for item in rankings:
            kw = item.get("keyword")
            item_matrix = item.get("matrix") or {}
            if kw in matrix_map:
                merged_matrix = dict(matrix_map[kw])
                merged_matrix.update(item_matrix)
                item["matrix"] = merged_matrix
            else:
                item["matrix"] = item_matrix
            if not item.get("url") and item.get("matrix"):
                for m_val in item["matrix"].values():
                    if m_val.get("url"):
                        item["url"] = m_val["url"]
                        break
                        
        all_keywords = self.get_keywords(domain)
        for kw in all_keywords:
            if kw not in existing_kws:
                kw_matrix = matrix_map.get(kw, {})
                first_url = None
                for m_val in kw_matrix.values():
                    if m_val.get("url"):
                        first_url = m_val["url"]
                        break
                new_item = {
                    "keyword": kw,
                    "engine": "google",
                    "device": "desktop",
                    "found": False,
                    "rank": None,
                    "prev_rank": None,
                    "change": "—",
                    "url": first_url,
                    "title": None,
                    "top_competitor_domain": "—",
                    "top_competitor_url": "—",
                    "checked_at": "—",
                    "matrix": kw_matrix
                }
                rankings.append(new_item)
                existing_kws[kw] = new_item
                
        data["rankings"] = rankings
        return data

    def calculate_change(self, current_rank: Optional[int], prev_rank: Optional[int]) -> str:
        """İki tarama arasındaki sıra değişimini hesaplar."""
        if prev_rank is None and current_rank is not None:
            return "🆕 YENİ"
        if prev_rank is not None and current_rank is None:
            return f"❌ KAYIP (önce: {prev_rank})"
        if prev_rank is None and current_rank is None:
            return "—"
        
        diff = prev_rank - current_rank  # Pozitif değer yükselmeyi ifade eder (örn: 5'ten 3'e çıkmak +2)
        if diff > 0:
            return f"🟢 ↑ {diff} sıra yükseldi"
        elif diff < 0:
            return f"🔴 ↓ {abs(diff)} sıra düştü"
        else:
            return "⚪ Değişmedi (Aynı)"

    def save_run_results(
        self,
        domain: str,
        engine_name: str,
        device: str,
        location: str,
        language: str,
        results: List[KeywordRankResult],
        max_rank: int = DEFAULT_MAX_RESULTS,
        search_type: str = "web"
    ) -> Dict[str, str]:
        """Tüm sonuçları JSON, Markdown ve CSV olarak kaydeder."""
        domain_dir = self.get_domain_dir(domain)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        timestamp_slug = datetime.now().strftime("%Y%m%d_%H%M%S")

        st_clean = (search_type or "web").lower()
        prev_data = self.load_previous_data(domain, search_type=st_clean)
        prev_keywords = {item["keyword"]: item for item in prev_data.get("rankings", [])}
        matrix_map = self.get_aggregated_matrix_for_domain(domain)
        combo_key = f"{engine_name.lower()}_{device.lower()}_{st_clean}"
        legacy_key = f"{engine_name.lower()}_{device.lower()}"

        processed_rankings = []
        scanned_keywords = set()

        for res in results:
            scanned_keywords.add(res.keyword)
            prev_info = prev_keywords.get(res.keyword)
            prev_rank = prev_info.get("rank") if prev_info else None
            change_status = self.calculate_change(res.rank, prev_rank)

            top_comp_str = "—"
            top_comp_url = "—"
            if res.top_competitors:
                first_c = res.top_competitors[0]
                top_comp_str = f"{first_c.domain}"
                top_comp_url = first_c.url

            # Mevcut matrisi al ve bu çalıştırmayla güncelle
            kw_matrix = {}
            if prev_info and prev_info.get("matrix"):
                kw_matrix = dict(prev_info["matrix"])
            elif res.keyword in matrix_map:
                kw_matrix = dict(matrix_map[res.keyword])

            # SERP Özellikleri sözlüğü
            serp_feat_dict = {}
            if hasattr(res, "serp_features") and res.serp_features:
                sf = res.serp_features
                serp_feat_dict = {
                    "maps": sf.maps,
                    "maps_position": sf.maps_position,
                    "featured_snippet": sf.featured_snippet,
                    "images_pack": sf.images_pack,
                    "video_pack": sf.video_pack,
                    "social_profiles": sf.social_profiles,
                    "ai_overview": sf.ai_overview
                }

            matrix_entry = {
                "engine": engine_name.lower(),
                "device": device.lower(),
                "search_type": st_clean,
                "rank": res.rank,
                "max_rank": max_rank,
                "found": res.found,
                "change": change_status,
                "url": res.url,
                "top_competitor_domain": top_comp_str,
                "top_competitor_url": top_comp_url,
                "checked_at": now_str,
                "serp_features": serp_feat_dict
            }
            kw_matrix[combo_key] = matrix_entry
            if st_clean == "web":
                kw_matrix[legacy_key] = matrix_entry

            best_url = res.url or (prev_info.get("url") if prev_info else None)
            if not best_url:
                for m_val in kw_matrix.values():
                    if m_val.get("url"):
                        best_url = m_val["url"]
                        break

            item_dict = {
                "keyword": res.keyword,
                "engine": res.engine,
                "device": device.lower(),
                "found": res.found,
                "rank": res.rank,
                "max_rank": max_rank,
                "prev_rank": prev_rank,
                "change": change_status,
                "url": best_url,
                "title": res.title,
                "top_competitor_domain": top_comp_str,
                "top_competitor_url": top_comp_url,
                "checked_at": now_str,
                "search_type": st_clean,
                "serp_features": serp_feat_dict,
                "matrix": kw_matrix
            }
            processed_rankings.append(item_dict)

        # Bu taramada taranmayan diğer anahtar kelimelerin de kaybolmaması için koru
        for kw, prev_item in prev_keywords.items():
            if kw not in scanned_keywords:
                processed_rankings.append(prev_item)

        full_payload = {
            "domain": domain,
            "engine": engine_name,
            "device": device,
            "search_type": st_clean,
            "location": location,
            "language": language,
            "max_rank": max_rank,
            "last_updated": now_str,
            "rankings": processed_rankings
        }

        # 1. Ham JSON olarak kaydet (Hem güncel hem zaman damgalı)
        current_json_path = os.path.join(domain_dir, "current_rankings.json")
        # Dikey arama için ayrı güncel dosya (örn: current_rankings_images.json)
        vert_json_path = os.path.join(domain_dir, f"current_rankings_{st_clean}.json") if st_clean != "web" else current_json_path
        engine_json_path = os.path.join(domain_dir, f"rankings_{engine_name.lower()}_{st_clean}.json" if st_clean != "web" else f"rankings_{engine_name.lower()}.json")
        history_json_path = os.path.join(domain_dir, f"history_{timestamp_slug}_{st_clean}.json")

        with open(vert_json_path, "w", encoding="utf-8") as f:
            json.dump(full_payload, f, ensure_ascii=False, indent=2)
        if st_clean != "web" and os.path.exists(current_json_path):
            # Web aramasının current_rankings.json dosyasını da koru
            pass
        elif st_clean == "web":
            with open(current_json_path, "w", encoding="utf-8") as f:
                json.dump(full_payload, f, ensure_ascii=False, indent=2)
        with open(engine_json_path, "w", encoding="utf-8") as f:
            json.dump(full_payload, f, ensure_ascii=False, indent=2)
        with open(history_json_path, "w", encoding="utf-8") as f:
            json.dump(full_payload, f, ensure_ascii=False, indent=2)

        # SQLite veritabanına atomik olarak kaydet
        try:
            sqlite_storage.record_scan_results(
                domain=domain,
                engine=engine_name,
                device=device,
                search_type=st_clean,
                location=location,
                language=language,
                max_rank=max_rank,
                results=results
            )
        except Exception as sq_err:
            print(f"[SQLite Save Error]: {sq_err}")

        # 2. Güncel Takip Tablosu (Markdown)
        current_md_path = os.path.join(domain_dir, "current_rankings.md")
        md_content = self._generate_markdown_table(domain, full_payload)
        with open(current_md_path, "w", encoding="utf-8") as f:
            f.write(md_content)

        # 3. CSV formatında kaydet
        current_csv_path = os.path.join(domain_dir, "current_rankings.csv")
        self._generate_csv(current_csv_path, processed_rankings)

        return {
            "dir": domain_dir,
            "markdown": current_md_path,
            "csv": current_csv_path,
            "json": current_json_path,
            "history": history_json_path
        }

    def _format_cell_rank(self, data: Optional[Dict[str, Any]], fallback_limit: int = 30) -> str:
        if not data:
            return "—"
        r = data.get("rank")
        if r is None:
            limit = data.get("max_rank") or fallback_limit or 30
            return f"{limit}+"
        return f"**#{r}**"

    def _minimize_url(self, url: Optional[str]) -> str:
        if not url or url == "—":
            return "—"
        try:
            from urllib.parse import urlparse
            p = urlparse(url).path
            if not p or p == "/":
                return "/ (Anasayfa)"
            if p.endswith("/") and len(p) > 1:
                p = p[:-1]
            return p
        except Exception:
            return "Link"

    def _generate_markdown_table(self, domain: str, data: Dict[str, Any]) -> str:
        domain_limit = data.get("max_rank", 30)
        lines = [
            f"# 🎯 {domain.upper()} - Güncel SEO Sıralama Takip Tablosu",
            f"",
            f"- **Son Güncelleme:** {data['last_updated']}",
            f"- **Hedef Alan Adı:** {domain}",
            f"- **Tarama Derinliği:** İlk {domain_limit} Sonuç",
            f"",
            f"| Sıra | Anahtar Kelime | Google 🖥️ | Google 📱 | Yandex 🖥️ | Yandex 📱 | Diğer | Hedef Sayfa | 1. Sıradaki Rakip |",
            f"|:---:|:---|:---:|:---:|:---:|:---:|:---:|:---|:---|"
        ]

        for i, item in enumerate(data["rankings"], 1):
            kw = item["keyword"]
            item_limit = item.get("max_rank", domain_limit)
            matrix = item.get("matrix") or {}
            g_desk = self._format_cell_rank(matrix.get("google_desktop"), item_limit)
            g_mob = self._format_cell_rank(matrix.get("google_mobile"), item_limit)
            y_desk = self._format_cell_rank(matrix.get("yandex_desktop"), item_limit)
            y_mob = self._format_cell_rank(matrix.get("yandex_mobile"), item_limit)
            other = self._format_cell_rank(matrix.get("bing_desktop") or matrix.get("duckduckgo_desktop"), item_limit)

            url = item.get("url")
            min_path = self._minimize_url(url)
            target_url_str = f"[{min_path}]({url})" if url and url != "—" else "—"

            comp = item.get("top_competitor_domain", "—")
            comp_url = item.get("top_competitor_url", "—")
            if comp != "—" and comp_url != "—":
                comp_str = f"[{comp}]({comp_url})"
            else:
                comp_str = comp

            lines.append(f"| {i} | `{kw}` | {g_desk} | {g_mob} | {y_desk} | {y_mob} | {other} | {target_url_str} | {comp_str} |")

        lines.extend([
            "",
            "---",
            "*Bu tablo Crawl4AI Canlı SEO Takip Aracı tarafından otomatik üretilmiştir.*"
        ])

        return "\n".join(lines)

    def _generate_csv(self, file_path: str, rankings: List[Dict[str, Any]]):
        with open(file_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow([
                "Anahtar Kelime",
                "Google Desktop",
                "Google Mobile",
                "Yandex Desktop",
                "Yandex Mobile",
                "Bing / DDG",
                "Hedef URL",
                "1. Rakip Domain",
                "Son Kontrol"
            ])
            for r in rankings:
                m = r.get("matrix") or {}
                gd_entry = m.get("google_desktop") or {}
                gm_entry = m.get("google_mobile") or {}
                yd_entry = m.get("yandex_desktop") or {}
                ym_entry = m.get("yandex_mobile") or {}
                ot_entry = m.get("bing_desktop") or m.get("duckduckgo_desktop") or {}

                gd = gd_entry.get("rank")
                gm = gm_entry.get("rank")
                yd = yd_entry.get("rank")
                ym = ym_entry.get("rank")
                ot = ot_entry.get("rank")

                item_limit = r.get("max_rank", 30)
                gd_limit = gd_entry.get("max_rank", item_limit)
                gm_limit = gm_entry.get("max_rank", item_limit)
                yd_limit = yd_entry.get("max_rank", item_limit)
                ym_limit = ym_entry.get("max_rank", item_limit)
                ot_limit = ot_entry.get("max_rank", item_limit)

                writer.writerow([
                    r["keyword"],
                    f"#{gd}" if gd is not None else (f"{gd_limit}+" if m.get("google_desktop") else "-"),
                    f"#{gm}" if gm is not None else (f"{gm_limit}+" if m.get("google_mobile") else "-"),
                    f"#{yd}" if yd is not None else (f"{yd_limit}+" if m.get("yandex_desktop") else "-"),
                    f"#{ym}" if ym is not None else (f"{ym_limit}+" if m.get("yandex_mobile") else "-"),
                    f"#{ot}" if ot is not None else "-",
                    r.get("url") or "",
                    r.get("top_competitor_domain", "—"),
                    r.get("checked_at", "")
                ])

    def get_keywords(self, domain: str) -> List[str]:
        """Domain'e ait kayıtlı anahtar kelimeleri getirir (özyinelemesiz)."""
        domain_dir = self.get_domain_dir(domain)
        kw_file = os.path.join(domain_dir, "keywords.txt")
        if os.path.exists(kw_file):
            try:
                with open(kw_file, "r", encoding="utf-8") as f:
                    keywords = [line.strip() for line in f if line.strip() and not line.strip().startswith("#")]
                    if keywords:
                        return keywords
            except Exception:
                pass

        # keywords.txt yoksa veya boşsa current_rankings.json'ı doğrudan oku (load_previous_data'yı çağırma)
        keywords: List[str] = []
        current_json_path = os.path.join(domain_dir, "current_rankings.json")
        if os.path.exists(current_json_path):
            try:
                with open(current_json_path, "r", encoding="utf-8") as f:
                    raw_data = json.load(f)
                keywords = [
                    item["keyword"].strip()
                    for item in raw_data.get("rankings", [])
                    if isinstance(item, dict) and item.get("keyword") and not str(item["keyword"]).strip().startswith("#")
                ]
            except Exception:
                keywords = []

        # Hâlâ boşsa SQLite veritabanından yedek olarak oku
        if not keywords:
            try:
                db_kws = sqlite_storage.get_keywords(self._sanitize_domain(domain))
                keywords = [k.strip() for k in db_kws if k and k.strip() and not k.strip().startswith("#")]
            except Exception:
                keywords = []

        if keywords:
            self.save_keywords(domain, keywords)
        return keywords

    def save_keywords(self, domain: str, keywords: List[str]) -> bool:
        """Domain'e ait anahtar kelimeleri keywords.txt dosyasına ve SQLite'a kaydeder."""
        domain_dir = self.get_domain_dir(domain)
        kw_file = os.path.join(domain_dir, "keywords.txt")
        cleaned = [k.strip() for k in keywords if k.strip()]
        try:
            sqlite_storage.save_keywords(domain, cleaned)
        except Exception:
            pass
        # Tekrarları temizle ama sırayı koru
        seen = set()
        deduped = []
        for k in cleaned:
            k_low = k.lower()
            if k_low not in seen:
                seen.add(k_low)
                deduped.append(k)
        try:
            with open(kw_file, "w", encoding="utf-8") as f:
                f.write("\n".join(deduped) + "\n")
            return True
        except Exception:
            return False

    def get_excluded_keywords(self, domain: str) -> List[str]:
        """Domain'e ait havuzdan çıkarılmış (hariç tutulan / pasif) kelimeleri getirir."""
        domain_dir = self.get_domain_dir(domain)
        ex_file = os.path.join(domain_dir, "excluded_keywords.txt")
        if os.path.exists(ex_file):
            try:
                with open(ex_file, "r", encoding="utf-8") as f:
                    return [line.strip() for line in f if line.strip() and not line.strip().startswith("#")]
            except Exception:
                pass
        return []

    def save_excluded_keywords(self, domain: str, keywords: List[str]) -> bool:
        """Domain'e ait havuzdan çıkarılmış kelimeleri excluded_keywords.txt dosyasına ve SQLite'a kaydeder."""
        domain_dir = self.get_domain_dir(domain)
        ex_file = os.path.join(domain_dir, "excluded_keywords.txt")
        cleaned = [k.strip() for k in keywords if k.strip()]
        try:
            sqlite_storage.save_excluded_keywords(domain, cleaned)
        except Exception:
            pass
        seen = set()
        deduped = []
        for k in cleaned:
            k_low = k.lower()
            if k_low not in seen:
                seen.add(k_low)
                deduped.append(k)
        try:
            with open(ex_file, "w", encoding="utf-8") as f:
                f.write("\n".join(deduped) + "\n")
            return True
        except Exception:
            return False

    def delete_history_record(self, domain: str, filename: str) -> bool:
        """Belirli bir geçmiş tarama kaydını (history_*.json) siler."""
        domain_dir = self.get_domain_dir(domain)
        # Güvenlik kontrolü (path traversal önleme)
        safe_filename = os.path.basename(filename)
        if not safe_filename.startswith("history_") or not safe_filename.endswith(".json"):
            return False
        fpath = os.path.join(domain_dir, safe_filename)
        if os.path.exists(fpath):
            try:
                os.remove(fpath)
                return True
            except Exception:
                return False
        return False

    def get_schedule(self, domain: str, now=None) -> Dict[str, Any]:
        """Domain'in periyodik tarama planını getirir."""
        domain_dir = self.get_domain_dir(domain)
        sched_file = os.path.join(domain_dir, "schedule.json")
        default_sched = {**DEFAULTS,
            "domain": domain,
            "enabled": False,
            "interval_hours": 24,
            "engine": "duckduckgo",
            "device": "desktop",
            "location": "tr",
            "language": "tr",
            "last_run": None,
            "next_run": None
        }
        if os.path.exists(sched_file):
            try:
                with open(sched_file, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    default_sched.update(loaded)
                    if default_sched['enabled'] and not default_sched.get('next_run'):
                        default_sched['next_run'] = next_due(normalize_settings(default_sched), now or datetime.now(UTC)).isoformat()
                    return default_sched
            except Exception:
                pass
        return default_sched

    @contextmanager
    def _schedule_lock(self, domain):
        with open(os.path.join(self.get_domain_dir(domain), '.schedule.lock'), 'a+') as lock:
            _flock(lock, blocking=True)
            try:
                yield
            finally:
                _funlock(lock)

    def _write_schedule(self, domain, data):
        directory = self.get_domain_dir(domain)
        fd, path = tempfile.mkstemp(prefix='.schedule-', dir=directory)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(path, os.path.join(directory, 'schedule.json'))
        finally:
            if os.path.exists(path):
                os.unlink(path)

    def save_schedule(self, domain: str, sched_data: Dict[str, Any], now=None) -> bool:
        """Settings only: clients cannot forge execution timestamps/outcomes."""
        if not isinstance(sched_data, dict):
            raise ValueError('Ayarlar JSON nesnesi olmalı')
        now = now or datetime.now(UTC)
        fields = set(DEFAULTS) | {'enabled','interval_hours','engine','device','location','language'}
        with self._schedule_lock(domain):
            current = self.get_schedule(domain, now=now)
            settings = {k:v for k,v in sched_data.items() if k in fields}
            if settings.get('schedule_mode') == 'fixed_time' and current['schedule_mode'] != 'fixed_time' and 'window_enabled' not in settings:
                settings['window_enabled'] = True
            changed = any(current.get(k) != v for k,v in settings.items())
            updated = normalize_settings({**current, **settings})
            if updated.get('engine') not in ('google','duckduckgo','bing','yandex'):
                raise ValueError('Geçersiz arama motoru')
            updated['domain'] = self._sanitize_domain(domain)
            if changed or not updated.get('next_run'):
                updated['next_run'] = next_due(updated,now).isoformat() if updated['enabled'] else None
            if not updated['enabled']:
                updated['next_run'] = None
            self._write_schedule(domain,updated)
        return True

    def prepare_schedule(self, domain, now=None):
        now = now or datetime.now(UTC)
        with self._schedule_lock(domain):
            s = normalize_settings(self.get_schedule(domain, now=now))
            if not s['enabled']:
                return s
            if s.get('outcome') in ('waiting','running'):
                with open(os.path.join(self.get_domain_dir(domain), '.schedule-run.lock'), 'a+') as run_lock:
                    try:
                        _flock(run_lock, blocking=False)
                    except BlockingIOError:
                        return s
                    try:
                        s.update(outcome='interrupted',finished_at=now.isoformat(),error='Önceki süreç tamamlanmadan kapandı')
                    finally:
                        _funlock(run_lock)
            due = parse_timestamp(s.get('next_run'))
            stale_fixed = bool(due and s['schedule_mode'] == 'fixed_time' and not s.get('remaining_keywords') and
                not slot_still_open(s,due,now))
            if not due:
                s['next_run'] = next_due(s,now).isoformat()
            elif due <= now and (not in_window(s,now) or stale_fixed):
                s['next_run'] = (next_window(s,now) if s.get('remaining_keywords') else next_due(s,now)).isoformat()
                s['outcome'] = 'paused_window' if s.get('remaining_keywords') else 'missed'
            # Persist synthesized legacy next_run before comparing/claiming.
            self._write_schedule(domain,s)
            return s

    def claim_schedule(self, domain, slot, now=None):
        """Hold an OS lock for the execution lifetime; crashes release it automatically."""
        now = now or datetime.now(UTC)
        lock = open(os.path.join(self.get_domain_dir(domain), '.schedule-run.lock'), 'a+')
        try:
            _flock(lock, blocking=False)
        except BlockingIOError:
            lock.close()
            return None
        try:
            with self._schedule_lock(domain):
                s = normalize_settings(self.get_schedule(domain,now=now))
                due = parse_timestamp(s.get('next_run'))
                if not s['enabled'] or s.get('next_run') != slot or not due or due > now or not in_window(s,now):
                    _funlock(lock)
                    lock.close()
                    return None
                token = {'id':uuid.uuid4().hex,'lock':lock}
                s.update(run_id=token['id'], scheduled_at=slot, claimed_at=now.isoformat(), started_at=None,
                         finished_at=None, outcome='waiting', error=None)
                s['next_run'] = next_due({**s,'started_at':now.isoformat()},now).isoformat()
                self._write_schedule(domain,s)
                return token
        except BaseException:
            _funlock(lock)
            lock.close()
            raise

    def mark_schedule_started(self, domain, token, now=None):
        now = now or datetime.now(UTC)
        with self._schedule_lock(domain):
            s = self.get_schedule(domain,now=now)
            if s.get('run_id') == token['id']:
                s.update(started_at=now.isoformat(),outcome='running')
                self._write_schedule(domain,s)

    def finish_schedule(self, domain, token, result, now=None):
        now = now or datetime.now(UTC)
        try:
            with self._schedule_lock(domain):
                s = self.get_schedule(domain,now=now)
                if s.get('run_id') != token['id']:
                    return
                outcome = result.get('outcome','failed')
                s.update(finished_at=now.isoformat(),outcome=outcome,error=result.get('error'))
                s['remaining_keywords'] = result.get('remaining_keywords',[]) if outcome == 'paused_window' else []
                s['resume_context'] = result.get('resume_context') if outcome == 'paused_window' else None
                if outcome == 'completed':
                    s['last_run'] = now.isoformat()
                if outcome == 'paused_window' and s['enabled']:
                    s['next_run'] = next_window(s,now).isoformat()
                self._write_schedule(domain,s)
        finally:
            _funlock(token['lock'])
            token['lock'].close()

    def get_all_schedules(self) -> List[Dict[str, Any]]:
        """Tüm kayıtlı domainlerin tarama planlarını döner."""
        results = []
        if not os.path.exists(self.base_dir):
            return results
        for entry in os.scandir(self.base_dir):
            if entry.is_dir():
                sched = self.get_schedule(entry.name)
                results.append(sched)
        return results

    def list_history_records(self, domain: str) -> List[Dict[str, str]]:
        """Domain'e ait geçmiş tarama raporlarını listeler."""
        domain_dir = self.get_domain_dir(domain)
        if not os.path.exists(domain_dir):
            return []
        
        records = []
        for fname in sorted(os.listdir(domain_dir), reverse=True):
            if fname.startswith("history_") and fname.endswith(".json"):
                path = os.path.join(domain_dir, fname)
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        records.append({
                            "filename": fname,
                            "date": data.get("last_updated", fname.replace("history_", "").replace(".json", "")),
                            "engine": data.get("engine", "google"),
                            "device": data.get("device", "desktop"),
                            "count": len(data.get("rankings", []))
                        })
                except Exception:
                    pass
        return records

    def load_history_record(self, domain: str, filename: str) -> Dict[str, Any]:
        """Belirli bir geçmiş tarama dosyasını yükler."""
        domain_dir = self.get_domain_dir(domain)
        # Güvenlik için path traversal engelle
        safe_filename = os.path.basename(filename)
        path = os.path.join(domain_dir, safe_filename)
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}



