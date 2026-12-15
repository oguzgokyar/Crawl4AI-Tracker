"""
CLIProxyAPI (OpenAI-Uyumlu) LLM İstemcisi
"""

import json
import re
from typing import Any, Dict, List, Optional

import aiohttp

from ..vault import vault_manager
from .base import DiscoveredKeyword


def _normalize_base_url(base_url: str) -> str:
    clean = (base_url or "http://127.0.0.1:8317/v1").strip().rstrip("/")
    if not clean.endswith("/v1") and "/v1/" not in clean:
        # Kullanıcı kök URL verdiyse /v1 eklemeden önce olduğu gibi koru, ancak standart OpenAI yolu /v1'dir
        return clean
    return clean


def _get_cliproxy_config(vault_id: int) -> Dict[str, str]:
    secret = vault_manager.get_secret_decrypted(vault_id)
    if not secret:
        raise ValueError(f"Vault kaydı bulunamadı (id={vault_id}).")
    if secret["provider"] != "cliproxy":
        raise ValueError("Seçilen Vault kaydı CLIProxyAPI sağlayıcısı değil.")
    payload = secret["payload"]
    return {
        "base_url": _normalize_base_url(payload.get("base_url") or "http://127.0.0.1:8317/v1"),
        "api_key": (payload.get("api_key") or "").strip(),
        "default_model": (payload.get("default_model") or "").strip(),
    }


def _build_headers(api_key: str) -> Dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


async def list_cliproxy_models(vault_id: int) -> List[str]:
    """CLIProxyAPI /models endpoint'inden aktif model listesini çeker."""
    cfg = _get_cliproxy_config(vault_id)
    url = f"{cfg['base_url']}/models"
    async with aiohttp.ClientSession() as session:
        async with session.get(
            url,
            headers=_build_headers(cfg["api_key"]),
            timeout=aiohttp.ClientTimeout(total=15),
        ) as resp:
            text = await resp.text()
            if resp.status != 200:
                vault_manager.mark_verified(vault_id, False, f"HTTP {resp.status}: {text[:200]}")
                raise RuntimeError(f"CLIProxyAPI model listesi alınamadı (HTTP {resp.status}): {text[:200]}")
            data = json.loads(text)

    vault_manager.mark_verified(vault_id, True)
    models = []
    for item in data.get("data") or data.get("models") or []:
        if isinstance(item, dict) and item.get("id"):
            models.append(item["id"])
        elif isinstance(item, str):
            models.append(item)
    return sorted(set(models))


async def test_cliproxy_connection(vault_id: int) -> Dict[str, Any]:
    """CLIProxyAPI bağlantısını test eder."""
    cfg = _get_cliproxy_config(vault_id)
    models = await list_cliproxy_models(vault_id)
    return {
        "success": True,
        "base_url": cfg["base_url"],
        "models_count": len(models),
        "models": models[:30],
    }


def parse_llm_keywords_json(raw_text: str) -> List[Dict[str, Any]]:
    """LLM çıktısındaki JSON nesnesini veya dizisini esnek biçimde ayrıştırır."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return []

    # ```json ... ``` bloğunu ayıkla
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    parsed: Any = None
    try:
        parsed = json.loads(cleaned)
    except Exception:
        # Metin içindeki ilk JSON objesini veya dizisini bulmayı dene
        obj_match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", cleaned)
        if obj_match:
            try:
                parsed = json.loads(obj_match.group(1))
            except Exception:
                parsed = None

    if isinstance(parsed, dict):
        items = parsed.get("keywords") or parsed.get("items") or parsed.get("results") or []
    elif isinstance(parsed, list):
        items = parsed
    else:
        return []

    out: List[Dict[str, Any]] = []
    for it in items:
        if isinstance(it, str) and it.strip():
            out.append({"keyword": it.strip()})
        elif isinstance(it, dict):
            kw = (it.get("keyword") or it.get("term") or it.get("query") or "").strip()
            if kw:
                out.append({
                    "keyword": kw,
                    "intent": (it.get("intent") or "").strip() or None,
                    "score": it.get("score") or it.get("priority"),
                    "page_url": (it.get("page_url") or it.get("url") or "").strip() or None,
                    "reason": (it.get("reason") or it.get("notes") or "").strip() or None,
                })
    return out


async def extract_keywords_with_llm(
    vault_id: int,
    domain: str,
    pages_summary: List[Dict[str, Any]],
    existing_keywords: Optional[List[str]] = None,
    excluded_keywords: Optional[List[str]] = None,
    language: str = "tr",
    target_count: int = 30,
    model: Optional[str] = None,
    extra_instructions: str = "",
) -> tuple[str, List[DiscoveredKeyword]]:
    """Sayfa özetlerini CLIProxyAPI üzerinden LLM'e gönderip SEO anahtar kelime adayları üretir."""
    cfg = _get_cliproxy_config(vault_id)
    chosen_model = (model or cfg["default_model"]).strip()
    if not chosen_model:
        avail = await list_cliproxy_models(vault_id)
        if not avail:
            raise ValueError("CLIProxyAPI üzerinde seçilebilecek aktif model bulunamadı.")
        chosen_model = avail[0]

    lang_label = {"tr": "Türkçe", "en": "İngilizce", "de": "Almanca"}.get(language.lower(), language)
    existing_sample = [k.strip() for k in (existing_keywords or []) if k.strip()][:120]
    excluded_sample = [k.strip() for k in (excluded_keywords or []) if k.strip()][:80]

    compact_pages = []
    for p in pages_summary[:25]:
        compact_pages.append({
            "url": p.get("url"),
            "title": p.get("title"),
            "meta_description": p.get("meta_description"),
            "headings": (p.get("headings") or [])[:8],
            "excerpt": (p.get("excerpt") or "")[:900],
        })

    system_prompt = (
        "Sen kıdemli bir SEO stratejistisin. Verilen web sitesi sayfalarını analiz ederek "
        "arama motorlarında yüksek ticari, yerel ve bilgilendirici potansiyele sahip gerçekçi "
        "SEO anahtar kelime adayları üretirsin. Yanıtını YALNIZCA geçerli JSON formatında ver."
    )

    user_prompt = {
        "task": f"'{domain}' web sitesinin taranan sayfalarına göre en değerli {target_count} yeni SEO anahtar kelimesini çıkar.",
        "target_language": lang_label,
        "rules": [
            "Gerçek kullanıcıların Google'da arayacağı 2-5 kelimelik net sorgular üret.",
            "Hem çekirdek hizmet/ürün terimlerini hem uzun kuyruk (long-tail) niyet kelimelerini kapsa.",
            "Zaten takip edilen veya hariç tutulan kelimeleri tekrar önerme.",
            "Her kelime için intent ('commercial', 'transactional', 'informational', 'local'), score (1-100), en uygun page_url ve kısa Türkçe reason alanlarını doldur.",
        ],
        "do_not_repeat_active": existing_sample,
        "do_not_suggest_excluded": excluded_sample,
        "extra_instructions": extra_instructions.strip() if extra_instructions else None,
        "scanned_pages": compact_pages,
        "output_schema": {
            "keywords": [
                {
                    "keyword": "örnek anahtar kelime",
                    "intent": "commercial",
                    "score": 88,
                    "page_url": f"https://{domain}/ornek-sayfa",
                    "reason": "Kısa gerekçe",
                }
            ]
        },
    }

    payload = {
        "model": chosen_model,
        "temperature": 0.3,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_prompt, ensure_ascii=False)},
        ],
    }

    url = f"{cfg['base_url']}/chat/completions"
    async with aiohttp.ClientSession() as session:
        async with session.post(
            url,
            json=payload,
            headers=_build_headers(cfg["api_key"]),
            timeout=aiohttp.ClientTimeout(total=120),
        ) as resp:
            raw_body = await resp.text()
            if resp.status != 200:
                vault_manager.mark_verified(vault_id, False, f"LLM HTTP {resp.status}: {raw_body[:200]}")
                raise RuntimeError(f"CLIProxyAPI isteği başarısız (HTTP {resp.status}): {raw_body[:250]}")

    data = json.loads(raw_body)
    choices = data.get("choices") or []
    content = ""
    if choices:
        content = ((choices[0].get("message") or {}).get("content")) or choices[0].get("text") or ""

    parsed_items = parse_llm_keywords_json(content)
    if not parsed_items:
        raise RuntimeError("LLM yanıtından geçerli anahtar kelime JSON'u ayrıştırılamadı.")

    vault_manager.mark_verified(vault_id, True)
    seen = set()
    results: List[DiscoveredKeyword] = []
    for item in parsed_items:
        kw = item["keyword"]
        if kw.lower() in seen:
            continue
        seen.add(kw.lower())
        score_val = None
        if item.get("score") is not None:
            try:
                score_val = max(1, min(100, int(item["score"])))
            except Exception:
                score_val = None
        results.append(
            DiscoveredKeyword(
                keyword=kw,
                source="llm",
                intent=item.get("intent"),
                score=score_val,
                page_url=item.get("page_url"),
                notes=item.get("reason") or f"LLM ({chosen_model})",
                extra={"model": chosen_model},
            )
        )

    results.sort(key=lambda x: x.score or 0, reverse=True)
    return chosen_model, results
