# Crawl4AI Tracker - one-shot installer (Windows PowerShell).
#
#   git clone https://github.com/oguzgokyar/Crawl4AI-Tracker.git
#   cd Crawl4AI-Tracker; powershell -ExecutionPolicy Bypass -File scripts\install.ps1
param([string]$Python = "python")
$ErrorActionPreference = "Stop"

$ProjectDir = Split-Path -Parent $PSScriptRoot

$Venv = Join-Path $ProjectDir ".venv"
if (-not (Test-Path (Join-Path $Venv "Scripts\python.exe"))) {
    Write-Host "▶ Sanal ortam oluşturuluyor: $Venv"
    & $Python -m venv $Venv
}
$Py = Join-Path $Venv "Scripts\python.exe"

Write-Host "▶ Python paketleri (Crawl4AI, Playwright, ...)"
& $Py -m pip install --upgrade pip wheel | Out-Null
& $Py -m pip install -r (Join-Path $ProjectDir "requirements.txt")

Write-Host "▶ Playwright Chromium kuruluyor"
& $Py -m playwright install chromium

Write-Host "▶ Crawl4AI kurulum sonrası ayarlar"
$Crawl4aiSetup = Join-Path $Venv "Scripts\crawl4ai-setup.exe"
if (Test-Path $Crawl4aiSetup) {
    & $Crawl4aiSetup
}

Write-Host "▶ Sağlık kontrolü"
& $Py (Join-Path $ProjectDir "doctor.py")

Write-Host "`n✅ Kurulum tamam. Panel: & '$Py' '$ProjectDir\vitrin_run.py' 8080"
