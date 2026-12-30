# Crawl4AI Tracker v2 - one-shot installer (Windows PowerShell)
# Mevcut uyumlu Playwright Chromium kurulumunu otomatik algılar; ikinci kopya indirmez.
param([string]$Python = "python")
$ErrorActionPreference = "Stop"

$ProjectDir = Split-Path -Parent $PSScriptRoot
Push-Location $ProjectDir
try {
    function Ensure-Chromium([scriptblock]$RunPy) {
        $found = (& $RunPy -c "from crawl4ai_tracker.adapters.browser.discovery import find_compatible_browsers_path; print(find_compatible_browsers_path() or '')").Trim()
        if ($found) {
            Write-Host "▶ Mevcut uyumlu Playwright Chromium bulundu (ikinci kurulum atlandı): $found" -ForegroundColor Green
            $envFile = Join-Path $ProjectDir ".env"
            $hasLine = (Test-Path $envFile) -and (Select-String -Path $envFile -Pattern "^PLAYWRIGHT_BROWSERS_PATH=" -Quiet)
            if (-not $hasLine) {
                Add-Content -Path $envFile -Value "PLAYWRIGHT_BROWSERS_PATH=$found"
                Write-Host "  ↳ .env içine PLAYWRIGHT_BROWSERS_PATH=$found yazıldı."
            }
        } else {
            Write-Host "▶ Uyumlu Playwright Chromium bulunamadı, kuruluyor..."
            & $RunPy -m playwright install chromium
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
    }

    if (Get-Command uv -ErrorAction SilentlyContinue) {
        Write-Host "▶ uv ile Python paketleri kuruluyor..."
        uv sync
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        Ensure-Chromium { param([Parameter(ValueFromRemainingArguments = $true)]$a) uv run python @a }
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
        Ensure-Chromium { param([Parameter(ValueFromRemainingArguments = $true)]$a) & $Py @a }
        & (Join-Path $Venv "Scripts\crawl4ai-tracker.exe") doctor --quick
        Write-Host "`n✅ Kurulum tamam. Başlatmak için: & '$Py' '$ProjectDir\vitrin_run.py' 8080"
    }
} finally {
    Pop-Location
}
