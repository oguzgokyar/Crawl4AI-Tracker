"""Lightweight PID 1 process supervisor for container-less hot-restart and auto-rollback."""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
import time
import tomllib
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT, Settings, get_settings

RESTART_EXIT_CODE = 75
CRASH_ROLLBACK_WINDOW_SECONDS = 10.0


def updates_root_dir(settings: Settings | None = None) -> Path:
    cfg = settings or get_settings()
    return cfg.data_dir.resolve() / "updates"


def active_state_path(updates_dir: Path) -> Path:
    return updates_dir / "active.json"


def read_build_meta() -> dict[str, str]:
    """Read optional build metadata stamped into Docker images (/app/.build_meta.json)."""
    candidates = [
        Path.cwd() / ".build_meta.json",
        PROJECT_ROOT / ".build_meta.json",
    ]
    for path in candidates:
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return {str(k): str(v) for k, v in data.items() if v is not None}
            except Exception:
                pass
    return {}


def compute_deps_hash(pyproject_path: Path | None = None) -> str:
    """Compute stable SHA256 prefix of sorted runtime dependencies from pyproject.toml."""
    candidates: list[Path] = []
    if pyproject_path is not None:
        candidates.append(pyproject_path)
    candidates.extend([Path.cwd() / "pyproject.toml", PROJECT_ROOT / "pyproject.toml"])

    for path in candidates:
        if path.is_file():
            try:
                parsed = tomllib.loads(path.read_text(encoding="utf-8"))
                deps = sorted(
                    str(d).strip()
                    for d in parsed.get("project", {}).get("dependencies", [])
                    if str(d).strip()
                )
                return hashlib.sha256("\n".join(deps).encode("utf-8")).hexdigest()[:16]
            except Exception:
                pass

    env_hash = os.environ.get("SEO_DEPS_HASH", "").strip()
    if env_hash:
        return env_hash
    return read_build_meta().get("deps_hash", "")


def read_active_state(updates_dir: Path) -> dict[str, Any]:
    path = active_state_path(updates_dir)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_active_state(updates_dir: Path, state: dict[str, Any]) -> None:
    updates_dir.mkdir(parents=True, exist_ok=True)
    path = active_state_path(updates_dir)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def is_valid_release_dir(release_dir: Path) -> bool:
    return (
        (release_dir / "src" / "crawl4ai_tracker" / "__init__.py").is_file()
        and (release_dir / "web" / "dist" / "index.html").is_file()
    )


def resolve_active_release(
    updates_dir: Path, *, image_built_at: str = ""
) -> tuple[str | None, Path | None, str]:
    """Return ``(sha, release_dir, built_at)`` if a valid, fresh overlay exists."""
    state = read_active_state(updates_dir)
    sha = str(state.get("current") or "").strip()
    built_at = str(state.get("current_built_at") or "").strip()
    installed_at = str(state.get("current_installed_at") or built_at).strip()
    if not sha:
        return None, None, ""

    # Compare against when the overlay was *installed* on this host, not when CI built the bundle
    # (Coolify often builds the base image minutes after CI built the bundle for the same commit).
    if image_built_at and installed_at and image_built_at > installed_at:
        return None, None, ""

    rel_dir = updates_dir / "releases" / sha
    if not is_valid_release_dir(rel_dir):
        return None, None, ""
    return sha, rel_dir, built_at


def rollback_active_state(updates_dir: Path) -> str | None:
    """Switch active overlay back to previous known-good release (or base image)."""
    state = read_active_state(updates_dir)
    prev_sha = str(state.get("previous") or "").strip()
    prev_built = str(state.get("previous_built_at") or "").strip()
    prev_installed = str(state.get("previous_installed_at") or prev_built).strip()
    if prev_sha and is_valid_release_dir(updates_dir / "releases" / prev_sha):
        write_active_state(
            updates_dir,
            {
                "current": prev_sha,
                "current_built_at": prev_built,
                "current_installed_at": prev_installed,
                "previous": None,
                "previous_built_at": "",
                "previous_installed_at": "",
            },
        )
        return prev_sha

    write_active_state(
        updates_dir,
        {
            "current": None,
            "current_built_at": "",
            "current_installed_at": "",
            "previous": None,
            "previous_built_at": "",
            "previous_installed_at": "",
        },
    )
    return None


def _build_worker_env(
    updates_dir: Path, *, image_built_at: str, base_deps_hash: str
) -> tuple[dict[str, str], str | None]:
    env = os.environ.copy()
    env["SEO_SUPERVISED"] = "1"
    env.setdefault("FORWARDED_ALLOW_IPS", "*")
    if base_deps_hash and not env.get("SEO_DEPS_HASH"):
        env["SEO_DEPS_HASH"] = base_deps_hash

    sha, rel_dir, built_at = resolve_active_release(updates_dir, image_built_at=image_built_at)
    if sha and rel_dir is not None:
        src_str = str(rel_dir / "src")
        existing_py = env.get("PYTHONPATH", "").strip()
        env["PYTHONPATH"] = f"{src_str}{os.pathsep}{existing_py}" if existing_py else src_str
        env["SEO_WEB_DIST_DIR"] = str(rel_dir / "web" / "dist")
        env["SEO_ACTIVE_RELEASE_SHA"] = sha
        env["SEO_ACTIVE_RELEASE_BUILT_AT"] = built_at
        env["SEO_ACTIVE_RELEASE_SOURCE"] = "overlay"
        return env, sha

    env.pop("SEO_ACTIVE_RELEASE_SHA", None)
    env.pop("SEO_ACTIVE_RELEASE_BUILT_AT", None)
    env["SEO_ACTIVE_RELEASE_SOURCE"] = "base"
    return env, None


def run_supervised_server(host: str = "0.0.0.0", port: int = 8080) -> int:
    """Run uvicorn as a supervised child process with zero-container-restart updates."""
    settings = get_settings()
    updates_dir = updates_root_dir(settings)
    meta = read_build_meta()
    image_built_at = (
        os.environ.get("SEO_BUILD_TIME", "").strip() or meta.get("built_at", "")
    )
    base_deps_hash = compute_deps_hash()

    stop_requested = False
    active_proc: subprocess.Popen[bytes] | None = None

    def _handle_signal(_signum: int, _frame: Any) -> None:
        nonlocal stop_requested
        stop_requested = True
        if active_proc is not None and active_proc.poll() is None:
            active_proc.terminate()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "crawl4ai_tracker.main:app",
        "--host",
        host,
        "--port",
        str(port),
        "--proxy-headers",
        "--log-level",
        "info",
    ]

    while not stop_requested:
        worker_env, active_sha = _build_worker_env(
            updates_dir,
            image_built_at=image_built_at,
            base_deps_hash=base_deps_hash,
        )
        tag = f"overlay:{active_sha[:7]}" if active_sha else "base"
        print(
            f"[Supervisor] Crawl4AI Tracker worker başlatılıyor ({tag}) → http://{host}:{port}",
            flush=True,
        )
        started_at = time.monotonic()
        active_proc = subprocess.Popen(cmd, env=worker_env)
        exit_code = active_proc.wait()
        active_proc = None

        if stop_requested:
            return 0

        if exit_code == RESTART_EXIT_CODE:
            print("[Supervisor] Güncelleme yeniden başlatma isteği alındı, worker yenileniyor...", flush=True)
            time.sleep(0.3)
            continue

        elapsed = time.monotonic() - started_at
        if exit_code != 0 and active_sha and elapsed < CRASH_ROLLBACK_WINDOW_SECONDS:
            rolled = rollback_active_state(updates_dir)
            target = rolled[:7] if rolled else "base"
            print(
                f"[Supervisor] Yeni sürüm ({active_sha[:7]}) {elapsed:.1f}s içinde çöktü "
                f"(exit={exit_code}); otomatik rollback → {target}",
                flush=True,
            )
            time.sleep(0.5)
            continue

        return exit_code

    return 0
