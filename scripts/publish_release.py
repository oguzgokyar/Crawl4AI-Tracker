"""Publish prebuilt self-update bundle directly to GitHub 'latest' release from local PC.

Usage:
    $env:GITHUB_TOKEN = "ghp_..."
    uv run python scripts/publish_release.py
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
REPO = os.environ.get("SEO_GITHUB_REPO", "oguzgokyar/Crawl4AI-Tracker").strip()
TAG = os.environ.get("SEO_GITHUB_RELEASE_TAG", "latest").strip() or "latest"


def build_bundle() -> tuple[bytes, dict[str, object]]:
    dist_dir = ROOT / "web" / "dist"
    if not (dist_dir / "index.html").is_file():
        raise SystemExit("web/dist bulunamadı. Önce 'pnpm.cmd --dir web run build' çalıştırın.")

    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = str(pyproject.get("project", {}).get("version", "2.0.0"))
    deps = sorted(
        str(d).strip()
        for d in pyproject.get("project", {}).get("dependencies", [])
        if str(d).strip()
    )
    deps_hash = hashlib.sha256("\n".join(deps).encode("utf-8")).hexdigest()[:16]

    full_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    short_sha = full_sha[:7]
    built_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    log_raw = subprocess.check_output(
        ["git", "log", "-n", "10", "--format=%h%x1f%s%x1f%cI"],
        cwd=ROOT,
        text=True,
    )
    commits = []
    for line in log_raw.splitlines():
        parts = line.split("\x1f")
        if len(parts) == 3:
            commits.append({"sha": parts[0], "message": parts[1], "date": parts[2]})

    bundle_name = "crawl4ai-tracker-bundle.tar.gz"
    buf = io.BytesIO()

    def _filter(ti: tarfile.TarInfo) -> tarfile.TarInfo | None:
        if "__pycache__" in ti.name or ti.name.endswith((".pyc", ".pyo")):
            return None
        return ti

    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        tf.add(ROOT / "src" / "crawl4ai_tracker", arcname="src/crawl4ai_tracker", filter=_filter)
        tf.add(dist_dir, arcname="web/dist")
        tf.add(ROOT / "pyproject.toml", arcname="pyproject.toml")

    bundle_bytes = buf.getvalue()
    manifest: dict[str, object] = {
        "version": version,
        "sha": full_sha,
        "short_sha": short_sha,
        "branch": "main",
        "built_at": built_at,
        "deps_hash": deps_hash,
        "bundle_name": bundle_name,
        "bundle_sha256": hashlib.sha256(bundle_bytes).hexdigest(),
        "bundle_size": len(bundle_bytes),
        "commits": commits,
    }
    return bundle_bytes, manifest


def upload_release(token: str, bundle_bytes: bytes, manifest: dict[str, object]) -> None:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "Crawl4AI-Tracker-Publisher",
    }
    short_sha = str(manifest["short_sha"])
    notes = f"Prebuilt self-update bundle for commit `{short_sha}`."

    with httpx.Client(timeout=60.0) as client:
        rel_resp = client.get(
            f"https://api.github.com/repos/{REPO}/releases/tags/{TAG}", headers=headers
        )
        if rel_resp.status_code == 404:
            rel_resp = client.post(
                f"https://api.github.com/repos/{REPO}/releases",
                headers=headers,
                json={
                    "tag_name": TAG,
                    "target_commitish": "main",
                    "name": f"Latest ({short_sha})",
                    "body": notes,
                    "draft": False,
                    "prerelease": False,
                },
            )
            rel_resp.raise_for_status()
            release = rel_resp.json()
        else:
            rel_resp.raise_for_status()
            release = rel_resp.json()
            client.patch(
                f"https://api.github.com/repos/{REPO}/releases/{release['id']}",
                headers=headers,
                json={"name": f"Latest ({short_sha})", "body": notes},
            ).raise_for_status()

        upload_url = str(release["upload_url"]).split("{")[0]
        existing_assets = {
            a["name"]: a["id"] for a in release.get("assets", []) if isinstance(a, dict)
        }

        manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        for name, payload, ctype in (
            ("manifest.json", manifest_bytes, "application/json"),
            ("crawl4ai-tracker-bundle.tar.gz", bundle_bytes, "application/gzip"),
        ):
            if name in existing_assets:
                client.delete(
                    f"https://api.github.com/repos/{REPO}/releases/assets/{existing_assets[name]}",
                    headers=headers,
                ).raise_for_status()
            up = client.post(
                f"{upload_url}?name={name}",
                headers={**headers, "Content-Type": ctype},
                content=payload,
            )
            up.raise_for_status()
            print(f"Yüklendi: {name} ({len(payload) // 1024} KB)")


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("Hata: GITHUB_TOKEN ortam değişkeni tanımlı değil (contents: write yetkisi gerekir).")
        return 1
    bundle_bytes, manifest = build_bundle()
    upload_release(token, bundle_bytes, manifest)
    print(f"Tamamlandı: https://github.com/{REPO}/releases/tag/{TAG} ({manifest['short_sha']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
