#!/usr/bin/env python3
"""
SEO Rank Tracker - Crawl4AI ile Çoklu Arama Motoru Sıralama Takip Aracı
"""

import sys
import os
import argparse
import asyncio
import importlib.util
from typing import List

# Klasör adından bağımsız paket yükleme (seo_rank_tracker, Crawl4AI-Tracker, Vitrin vb.)
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_PARENT_DIR = os.path.dirname(_THIS_DIR)
if _PARENT_DIR not in sys.path:
    sys.path.insert(0, _PARENT_DIR)
if "seo_rank_tracker" not in sys.modules:
    _init_file = os.path.join(_THIS_DIR, "__init__.py")
    if os.path.isfile(_init_file):
        _spec = importlib.util.spec_from_file_location(
            "seo_rank_tracker",
            _init_file,
            submodule_search_locations=[_THIS_DIR],
        )
        if _spec and _spec.loader:
            _mod = importlib.util.module_from_spec(_spec)
            sys.modules["seo_rank_tracker"] = _mod
            _spec.loader.exec_module(_mod)

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.prompt import Prompt

from seo_rank_tracker.config import DEVICE_PROFILES, LOCATIONS, LANGUAGES, DEFAULT_MAX_RESULTS, DEFAULT_DELAY_SECONDS
from seo_rank_tracker.engines import AVAILABLE_ENGINES, get_engine
from seo_rank_tracker.storage import StorageManager
from seo_rank_tracker.tracker import SeoRankTracker

console = Console()

def interactive_wizard():
    console.print("\n[bold cyan]╔══════════════════════════════════════════════════════════════╗[/bold cyan]")
    console.print("[bold cyan]║      🔍 CRAWL4AI SEO SIRALAMA TAKİP SİHİRBAZI                ║[/bold cyan]")
    console.print("[bold cyan]╚══════════════════════════════════════════════════════════════╝[/bold cyan]\n")

    # 1. Arama Motoru Seçimi
    console.print("[bold yellow]1. Arama Motoru Seçin:[/bold yellow]")
    for key, engine_cls in AVAILABLE_ENGINES.items():
        console.print(f"  • [bold green]{key}[/bold green] ({engine_cls.display_name})")
    engine_choice = Prompt.ask("Arama Motoru", choices=list(AVAILABLE_ENGINES.keys()), default="duckduckgo")

    # 2. Cihaz Seçimi
    console.print("\n[bold yellow]2. Cihaz Seçin:[/bold yellow]")
    for key, dev in DEVICE_PROFILES.items():
        console.print(f"  • [bold green]{key}[/bold green]: {dev['name']}")
    device_choice = Prompt.ask("Cihaz", choices=list(DEVICE_PROFILES.keys()), default="desktop")

    # 3. Lokasyon ve Dil Seçimi
    console.print("\n[bold yellow]3. Lokasyon ve Dil Seçin:[/bold yellow]")
    for key, loc in LOCATIONS.items():
        console.print(f"  • [bold green]{key}[/bold green]: {loc['name']}")
    location_choice = Prompt.ask("Lokasyon", choices=list(LOCATIONS.keys()), default="tr")

    for key, lng in LANGUAGES.items():
        console.print(f"  • [bold green]{key}[/bold green]: {lng['name']}")
    lang_choice = Prompt.ask("Dil", choices=list(LANGUAGES.keys()), default="tr")

    # 4. Alan Adı
    console.print("\n[bold yellow]4. Hedef Alan Adı:[/bold yellow]")
    domain_choice = Prompt.ask("Hedef Domain (örn: fortispergola.com, atolyehanem.com)").strip()
    while not domain_choice:
        domain_choice = Prompt.ask("[red]Geçerli bir domain giriniz[/red]").strip()

    # 5. Anahtar Kelimeler
    console.print("\n[bold yellow]5. Aranacak Anahtar Kelimeler (Virgülle ayırarak giriniz):[/bold yellow]")
    kw_input = Prompt.ask("Anahtar Kelimeler (örn: biyoklimatik pergola istanbul, pergola tente fiyatları)")
    keywords = [k.strip() for k in kw_input.split(",") if k.strip()]
    while not keywords:
        kw_input = Prompt.ask("[red]En az bir anahtar kelime giriniz[/red]")
        keywords = [k.strip() for k in kw_input.split(",") if k.strip()]

    return {
        "engine": engine_choice,
        "device": device_choice,
        "location": location_choice,
        "language": lang_choice,
        "domain": domain_choice,
        "keywords": keywords,
        "limit": DEFAULT_MAX_RESULTS,
        "delay": DEFAULT_DELAY_SECONDS
    }

async def run_tracker(args_dict):
    domain = args_dict["domain"]
    engine_name = args_dict["engine"]
    device = args_dict["device"]
    location = args_dict["location"]
    language = args_dict["language"]
    keywords = args_dict["keywords"]
    limit = args_dict["limit"]
    delay = args_dict["delay"]

    engine = get_engine(engine_name)
    storage = StorageManager()

    # Özet Başlık Paneli
    info_text = (
        f"[bold white]Hedef Domain:[/] [bold cyan]{domain}[/]\n"
        f"[bold white]Arama Motoru:[/] [yellow]{engine.display_name}[/]  |  "
        f"[bold white]Cihaz:[/] [green]{DEVICE_PROFILES[device]['name']}[/]\n"
        f"[bold white]Lokasyon:[/] {LOCATIONS[location]['name']} ({location.upper()})  |  "
        f"[bold white]Dil:[/] {LANGUAGES[language]['name']} ({language.upper()})\n"
        f"[bold white]Kelime Sayısı:[/] {len(keywords)} adet  |  "
        f"[bold white]Maksimum Tarama:[/] İlk {limit} sonuç"
    )
    console.print(Panel(info_text, title="🚀 Crawl4AI Canlı SEO Sıralama Takibi", border_style="cyan"))

    tracker = SeoRankTracker(
        engine=engine,
        domain=domain,
        keywords=keywords,
        device=device,
        location=location,
        language=language,
        max_rank=limit,
        delay_seconds=delay
    )

    # Canlı Akış Bildirimi
    console.print("\n[bold yellow]⚡ Canlı Tarama Başlıyor...[/bold yellow]\n")

    def progress_callback(idx, total, kw, res):
        if res.found:
            rank_display = f"[bold green]✅ {res.rank}. SIRA[/bold green]"
            url_display = f"[dim cyan]{res.url}[/dim cyan]"
        else:
            rank_display = f"[bold red]⚠️ İlk {limit} Dışı[/bold red]"
            if res.top_competitors:
                top1 = res.top_competitors[0]
                url_display = f"[dim]1. Rakip: {top1.domain}[/dim]"
            else:
                url_display = "[dim]Sonuç alınamadı[/dim]"

        console.print(f"[{idx}/{total}] [bold]{kw}[/bold] ➔ {rank_display} | {url_display}")

    # Taramayı Yürüt
    results = await tracker.run_scan(on_progress=progress_callback)

    # Sonuçları Kaydet (Tarihsel karşılaştırma ve takip tablosu üretimi)
    saved_files = storage.save_run_results(
        domain=domain,
        engine_name=engine_name,
        device=device,
        location=location,
        language=language,
        results=results,
        max_rank=limit
    )

    # Nihai Özet Tablosu
    console.print("\n" + "=" * 70)
    console.print("[bold green]📊 GÜNCEL SIRALAMA TAKİP TABLOSU[/bold green]")
    console.print("=" * 70)

    table = Table(title=f"{domain.upper()} - Sıralama Özeti", show_header=True, header_style="bold magenta")
    table.add_column("#", style="dim", width=4, justify="center")
    table.add_column("Anahtar Kelime", style="bold white", min_width=25)
    table.add_column("Sıra", justify="center", min_width=12)
    table.add_column("Değişim", justify="center", min_width=15)
    table.add_column("1. Sıradaki Rakip", style="dim", min_width=20)

    # Kaydedilen json dosyasından karşılaştırmalı verileri al
    current_data = storage.load_previous_data(domain)
    rankings_data = current_data.get("rankings", [])

    for i, item in enumerate(rankings_data, 1):
        r_val = item.get("rank")
        if r_val:
            rank_text = f"[bold green]{r_val}. Sıra[/bold green]"
        else:
            rank_text = "[red]İlk 30 Dışı[/red]"

        change_text = item.get("change", "—")
        comp = item.get("top_competitor_domain", "—")

        table.add_row(str(i), item["keyword"], rank_text, change_text, comp)

    console.print(table)

    # Kayıt Bilgilendirme Kutusu
    save_info = (
        f"[bold green]✔ Taramalar başarıyla tamamlandı ve arşivlendi![/bold green]\n\n"
        f"📄 [bold white]Güncel Takip Tablosu (Markdown):[/] [cyan]{saved_files['markdown']}[/cyan]\n"
        f"📊 [bold white]Excel / E-Tablo Uyumlu (CSV):[/]   [cyan]{saved_files['csv']}[/cyan]\n"
        f"💾 [bold white]Son Durum Verisi (JSON):[/]        [cyan]{saved_files['json']}[/cyan]\n"
        f"🕒 [bold white]Geçmiş Arşiv Logu (JSON):[/]       [cyan]{saved_files['history']}[/cyan]"
    )
    console.print(Panel(save_info, title="💾 Kayıt Başarılı", border_style="green"))

def main():
    parser = argparse.ArgumentParser(description="Crawl4AI Çoklu Arama Motoru SEO Sıralama Takip Aracı")
    parser.add_argument("-e", "--engine", choices=list(AVAILABLE_ENGINES.keys()), default=None, help="Arama motoru seçimi")
    parser.add_argument("-d", "--domain", type=str, default=None, help="Hedef alan adı (örn: fortispergola.com)")
    parser.add_argument("-k", "--keywords", nargs="+", default=None, help="Takip edilecek anahtar kelimeler")
    parser.add_argument("-f", "--file", type=str, default=None, help="Anahtar kelimelerin bulunduğu dosya yolu")
    parser.add_argument("--device", choices=list(DEVICE_PROFILES.keys()), default="desktop", help="Cihaz seçimi (desktop/mobile)")
    parser.add_argument("--location", choices=list(LOCATIONS.keys()), default="tr", help="Lokasyon kodu (tr, us, de, uk)")
    parser.add_argument("--lang", choices=list(LANGUAGES.keys()), default="tr", help="Dil kodu (tr, en, de)")
    parser.add_argument("--limit", type=int, default=DEFAULT_MAX_RESULTS, help="İlk kaç sonuca bakılacağı (varsayılan: 30)")
    parser.add_argument("--delay", type=float, default=DEFAULT_DELAY_SECONDS, help="İstekler arası bekleme saniyesi")
    parser.add_argument("-i", "--interactive", action="store_true", help="İnteraktif sihirbaz modunu başlat")

    args = parser.parse_args()

    # Eğer argümanlar eksikse veya -i verildiyse sihirbazı başlat
    if args.interactive or not args.domain or (not args.keywords and not args.file):
        args_dict = interactive_wizard()
    else:
        keywords = []
        if args.keywords:
            for item in args.keywords:
                for part in item.split(","):
                    p_clean = part.strip()
                    if p_clean:
                        keywords.append(p_clean)
        if args.file and os.path.exists(args.file):
            with open(args.file, "r", encoding="utf-8") as f:
                for line in f:
                    kw = line.strip()
                    if kw and not kw.startswith("#"):
                        keywords.append(kw)

        args_dict = {
            "engine": args.engine or "duckduckgo",
            "device": args.device,
            "location": args.location,
            "language": args.lang,
            "domain": args.domain,
            "keywords": keywords,
            "limit": args.limit,
            "delay": args.delay
        }

    asyncio.run(run_tracker(args_dict))

if __name__ == "__main__":
    main()
