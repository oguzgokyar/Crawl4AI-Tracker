# Crawl4AI Tracker - one-shot installer (Windows PowerShell).
#
#   git clone https://github.com/oguzgokyar/Crawl4AI-Tracker.git seo_rank_tracker
#   cd seo_rank_tracker; powershell -ExecutionPolicy Bypass -File scripts\install.ps1
param([string]$Python = "python")
$ErrorActionPreference = "Stop"

$ProjectDir = Split-Path -Parent $PSScriptRoot
$ParentDir = Split-Path -Parent $ProjectDir
if ((Split-Path -Leaf $ProjectDir) -ne "seo_rank_tracker") {
    Write-Error "Klasör adı 'seo_rank_tracker' olmalı: git clone https://github.com/oguzgokyar/Crawl4AI-Tracker.git seo_rank_tracker"
}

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
& (Join-Path $Venv "Scripts\crawl4ai-setup.exe")

Write-Host "▶ Sağlık kontrolü"
Push-Location $ParentDir
try { & $Py -m seo_rank_tracker.doctor } finally { Pop-Location }

Write-Host "`n✅ Kurulum tamam. Panel: cd $ParentDir; $Py -m seo_rank_tracker.dashboard 8080"
