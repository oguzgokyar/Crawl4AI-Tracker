"""Automated AI Knowledge Vault sync & drift checker.

Verifies:
1. Generates vault/01-Architecture/api-surface.generated.md from web/openapi.json.
2. Every non-template note has valid YAML frontmatter with required keys.
3. Every source_files entry resolves to a real path in the repository.
4. Every [[wikilink]] resolves to an existing note/base/canvas in vault/.
5. Every backend slice in src/crawl4ai_tracker/modules/* has a module card in vault/02-Modules/.
6. Every .base file is valid YAML and every .canvas file has valid JSON + edge references.
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
VAULT_DIR = ROOT / "vault"
OPENAPI_PATH = ROOT / "web" / "openapi.json"
API_SURFACE_PATH = VAULT_DIR / "01-Architecture" / "api-surface.generated.md"
MODULES_SRC_DIR = ROOT / "src" / "crawl4ai_tracker" / "modules"

MODULE_CARD_ALIASES = {"vault": "credential-vault"}
REQUIRED_FRONTMATTER = ("id", "title", "type", "status", "last_verified")
WIKILINK_RE = re.compile(r"!?\[\[([^\[\]]+)\]\]")


def generate_api_surface() -> None:
    if not OPENAPI_PATH.is_file():
        return
    spec: dict[str, Any] = json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))
    by_tag: dict[str, list[tuple[str, str, str]]] = defaultdict(list)

    for path, methods in sorted((spec.get("paths") or {}).items()):
        if not isinstance(methods, dict):
            continue
        for method, meta in methods.items():
            if method.lower() not in ("get", "post", "put", "patch", "delete"):
                continue
            tags = meta.get("tags") or ["general"]
            summary = str(meta.get("summary") or meta.get("operationId") or "").strip()
            by_tag[str(tags[0])].append((method.upper(), path, summary))

    today = datetime.now(UTC).strftime("%Y-%m-%d")
    lines = [
        "---",
        "id: arch-api-surface",
        "title: Otomatik Üretilen API Yüzeyi (OpenAPI 3.1)",
        "type: architecture",
        "status: active",
        "scope: backend",
        "tags:",
        "  - architecture",
        "  - openapi",
        "  - generated",
        "source_files:",
        "  - src/crawl4ai_tracker/main.py",
        f"last_verified: {today}",
        "---",
        "",
        "# API Yüzeyi (Otomatik Üretildi)",
        "",
        "> [!note] Elle Düzenlemeyin",
        "> Bu dosya `web/openapi.json` üzerinden `scripts/check_vault.py` tarafından otomatik üretilir.",
        "",
    ]

    for tag in sorted(by_tag.keys()):
        lines.append(f"## `{tag}`")
        lines.append("")
        lines.append("| Method | Endpoint | İşlem |")
        lines.append("|---|---|---|")
        for method, path, summary in by_tag[tag]:
            lines.append(f"| `{method}` | `{path}` | {summary} |")
        lines.append("")

    API_SURFACE_PATH.write_text("\n".join(lines), encoding="utf-8")


def parse_frontmatter(text: str) -> tuple[dict[str, Any] | None, str]:
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        return None, text
    parts = re.split(r"^---\s*$", text, maxsplit=2, flags=re.MULTILINE)
    if len(parts) < 3:
        return None, text
    data = yaml.safe_load(parts[1])
    return (data if isinstance(data, dict) else {}), parts[2]


def build_vault_targets() -> set[str]:
    targets: set[str] = set()
    for p in VAULT_DIR.rglob("*"):
        if not p.is_file() or ".obsidian" in p.parts:
            continue
        rel = p.relative_to(VAULT_DIR).as_posix()
        targets.add(rel)
        targets.add(p.name)
        targets.add(p.stem)
        if p.suffix == ".md":
            targets.add(rel[:-3])
    return targets


def check_vault() -> list[str]:
    errors: list[str] = []
    if not VAULT_DIR.is_dir():
        return ["vault/ dizini bulunamadı."]

    generate_api_surface()
    targets = build_vault_targets()

    # 1. Check Markdown notes
    for md_path in sorted(VAULT_DIR.rglob("*.md")):
        if ".obsidian" in md_path.parts:
            continue
        rel = md_path.relative_to(VAULT_DIR).as_posix()
        is_template = rel.startswith("99-Templates/")
        content = md_path.read_text(encoding="utf-8")
        fm, body = parse_frontmatter(content)

        if not is_template:
            if fm is None:
                errors.append(f"{rel}: YAML frontmatter eksik.")
                continue
            for key in REQUIRED_FRONTMATTER:
                if not fm.get(key):
                    errors.append(f"{rel}: Zorunlu frontmatter alanı eksik: '{key}'.")

            for src in fm.get("source_files") or []:
                if not (ROOT / str(src)).exists():
                    errors.append(f"{rel}: Var olmayan source_files yolu: '{src}'.")

            # Token budget check for index & module cards
            line_count = len(content.splitlines())
            if (rel == "00-Index.md" or rel.startswith("02-Modules/")) and line_count > 120:
                errors.append(f"{rel}: Dosya {line_count} satır (>120 satır token bütçesi aşıldı).")

        # Verify wikilinks (skip fenced code blocks and template placeholders)
        if not is_template:
            clean_text = re.sub(r"```[\s\S]*?```", "", content)
            for match in WIKILINK_RE.finditer(clean_text):
                raw_target = match.group(1).split("|")[0].split("#")[0].strip()
                if not raw_target:
                    continue
                if raw_target not in targets:
                    errors.append(f"{rel}: Kırık wikilink -> [[{raw_target}]]")

    # 2. Check backend module coverage
    if MODULES_SRC_DIR.is_dir():
        for mod_dir in sorted(MODULES_SRC_DIR.iterdir()):
            if not mod_dir.is_dir() or mod_dir.name.startswith("_"):
                continue
            card_name = MODULE_CARD_ALIASES.get(mod_dir.name, mod_dir.name)
            card_file = VAULT_DIR / "02-Modules" / f"{card_name}.md"
            if not card_file.is_file():
                errors.append(
                    f"Modül kartı eksik: src/.../modules/{mod_dir.name} için vault/02-Modules/{card_name}.md bulunamadı."
                )

    # 3. Validate .base YAML files
    for base_path in sorted(VAULT_DIR.rglob("*.base")):
        rel = base_path.relative_to(VAULT_DIR).as_posix()
        try:
            parsed = yaml.safe_load(base_path.read_text(encoding="utf-8"))
            if not isinstance(parsed, dict) or not parsed.get("views"):
                errors.append(f"{rel}: Geçersiz .base dosyası ('views' eksik).")
        except Exception as exc:
            errors.append(f"{rel}: YAML hatası -> {exc}")

    # 4. Validate .canvas JSON files
    for canvas_path in sorted(VAULT_DIR.rglob("*.canvas")):
        rel = canvas_path.relative_to(VAULT_DIR).as_posix()
        try:
            canvas = json.loads(canvas_path.read_text(encoding="utf-8"))
            nodes = canvas.get("nodes") or []
            edges = canvas.get("edges") or []
            node_ids = {n["id"] for n in nodes if isinstance(n, dict) and "id" in n}
            if len(node_ids) != len(nodes):
                errors.append(f"{rel}: Tekrarlayan veya eksik node ID.")
            for edge in edges:
                if edge.get("fromNode") not in node_ids or edge.get("toNode") not in node_ids:
                    errors.append(f"{rel}: Geçersiz edge referansı -> {edge.get('id')}")
        except Exception as exc:
            errors.append(f"{rel}: JSON hatası -> {exc}")

    return errors


def main() -> int:
    errors = check_vault()
    if errors:
        print("Vault doğrulama hataları:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print("Vault kontrolleri geçti (frontmatter, source_files, wikilinks, modül kapsamı, .base, .canvas, API yüzeyi).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
