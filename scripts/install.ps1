# Crawl4AI Tracker v2 - one-shot installer (Windows PowerShell)
param([string]$Python = "python")
$ErrorActionPreference = "Stop"

$ProjectDir = Split-Path -Parent $PSScriptRoot
Push-Location $ProjectDir
try {
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        Write-Host "▶ uv ile Python ortamı ve paketler kuruluyor..."
        uv sync
        Write-Host "▶ Playwright Chromium kuruluyor..."
        uv run python -m playwright install chromium
        uv run crawl4ai-setup 2>$null
        if (Get-Command pnpm.cmd -ErrorAction SilentlyContinue) {
            Write-Host "▶ Frontend (React + Vite) derleniyor..."
            pnpm.cmd --dir web install
            pnpm.cmd --dir web run build
        }
        Write-Host "▶ Sağlık kontrolü..."
        uv run crawl4ai-tracker doctor --quick
        Write-Host "`n✅ Kurulum tamam. Başlatmak için: uv run python vitrin_run.py"
    } else {
        $Venv = Join-Path $ProjectDir ".venv"
        if (-not (Test-Path (Join-Path $Venv "Scripts\python.exe"))) {
            & $Python -m venv $Venv
        }
        $Py = Join-Path $Venv "Scripts\python.exe"
        & $Py -m pip install --upgrade pip wheel | Out-Null
        & $Py -m pip install -e $ProjectDir
        & $Py -m playwright install chromium
        & (Join-Path $Venv "Scripts\crawl4ai-tracker.exe") doctor --quick
        Write-Host "`n✅ Kurulum tamam. Başlatmak için: & '$Py' '$ProjectDir\vitrin_run.py' 8080"
    }
} finally {
    Pop-Location
}
