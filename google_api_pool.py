"""
Google Custom Search JSON API Havuz Motoru
Çoklu API anahtarı ve CX (Arama Motoru ID) rotasyonu ile sıfır CAPTCHA Google SERP takibi sağlar.
"""

import urllib.request
import urllib.parse
import json
from typing import List, Dict, Any, Optional
from seo_rank_tracker.engines.base import BaseEngine, SearchResultItem
from seo_rank_tracker.db_storage import sqlite_storage

class GoogleCustomSearchEngine:
    """Google Custom Search JSON API üzerinden arama yapan ve havuz rotasyonunu yöneten motor."""

    @staticmethod
    def search(
        keyword: str,
        location: str = "tr",
        language: str = "tr",
        num_results: int = 30
    ) -> List[SearchResultItem]:
        """
        Havuzdaki aktif bir Google API anahtarı ile arama yapar.
        Eğer kota aşılırsa (429 veya 403), otomatik olarak sıradaki anahtara geçer.
        """
        # Google Custom Search API tek istekte en fazla 10 sonuç döner (start parametresiyle 1, 11, 21...)
        max_to_fetch = min(num_results, 30)
        items_collected: List[SearchResultItem] = []
        seen_domains = set()
        current_rank = 1

        # Sayfalama: her çağrı 10 sonuç
        for start_idx in range(1, max_to_fetch + 1, 10):
            # Havuzdan müsait anahtar al
            key_data = sqlite_storage.get_next_available_google_key()
            if not key_data:
                print("[Google API Pool] ⚠️ Havuzda aktif veya kotası müsait Google API anahtarı kalmadı!")
                break

            key_id = key_data["id"]
            api_key = key_data["api_key"]
            cx = key_data["cx"]

            params = {
                "key": api_key,
                "cx": cx,
                "q": keyword,
                "gl": location.lower(),
                "hl": language.lower(),
                "num": min(10, max_to_fetch - start_idx + 1),
                "start": start_idx
            }

            url = f"https://www.googleapis.com/customsearch/v1?{urllib.parse.urlencode(params)}"
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
            )

            try:
                with urllib.request.urlopen(req, timeout=12) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode("utf-8"))
                        sqlite_storage.increment_google_key_usage(key_id, count=1)
                        
                        search_items = data.get("items", [])
                        if not search_items:
                            break

                        for it in search_items:
                            link = it.get("link", "")
                            title = it.get("title", "")
                            
                            # Domain temizle
                            parsed = urllib.parse.urlparse(link)
                            domain = parsed.netloc.lower()
                            if domain.startswith("www."):
                                domain = domain[4:]

                            if not domain or domain in seen_domains:
                                continue

                            seen_domains.add(domain)
                            items_collected.append(SearchResultItem(
                                rank=current_rank,
                                title=title[:80] if title else domain,
                                domain=domain,
                                url=link,
                                serp_type="organic"
                            ))
                            current_rank += 1

            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="ignore")
                err_msg = f"HTTP {e.code}: {err_body[:100]}"
                print(f"[Google API Pool] ❌ Key #{key_id} ({key_data['name']}) Hata aldı: {err_msg}")
                
                # Kota hatası ise anahtarı günün limitine ulaştır veya hatayı kaydet
                if e.code in (403, 429):
                    sqlite_storage.increment_google_key_usage(key_id, count=key_data["daily_limit"], error_msg="Günlük Kota Aşıldı (Quota Exceeded)")
                else:
                    sqlite_storage.increment_google_key_usage(key_id, count=0, error_msg=err_msg)
                
                # Sıradaki anahtarı denemek için aynı sayfayı tekrar dene
                continue

            except Exception as e:
                print(f"[Google API Pool] ❌ Beklenmeyen hata: {e}")
                sqlite_storage.increment_google_key_usage(key_id, count=0, error_msg=str(e))
                break

        return items_collected

    @staticmethod
    def test_key(api_key: str, cx: str) -> Dict[str, Any]:
        """Tek bir Google API anahtarını ve CX değerini anında test eder."""
        params = {
            "key": api_key.strip(),
            "cx": cx.strip(),
            "q": "google",
            "num": 1
        }
        url = f"https://www.googleapis.com/customsearch/v1?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    items_found = len(data.get("items", []))
                    return {
                        "success": True,
                        "status_code": 200,
                        "message": f"Bağlantı başarılı! {items_found} sonuç alındı.",
                        "search_title": data.get("items", [{}])[0].get("title", "") if items_found else ""
                    }
        except urllib.error.HTTPError as he:
            raw = he.read().decode("utf-8", errors="ignore")
            return {
                "success": False,
                "status_code": he.code,
                "message": f"HTTP {he.code}: {raw[:200]}"
            }
        except Exception as e:
            return {
                "success": False,
                "status_code": 0,
                "message": f"Bağlantı hatası: {str(e)}"
            }
