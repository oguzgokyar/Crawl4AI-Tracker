# AI-DX hızlı doğrulama scripti (Backend + OpenAPI + Vault + Frontend)
$ErrorActionPreference = "Stop"

function Invoke-Checked {
    param([string]$Label, [scriptblock]$Command)
    Write-Host "==> $Label" -ForegroundColor Cyan
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "Adım başarısız oldu ($Label) - çıkış kodu: $LASTEXITCODE"
    }
}

Invoke-Checked "1/6 Backend Ruff Lint" { uv run ruff check src tests scripts/check_vault.py }
Invoke-Checked "2/6 Backend Pyright Typecheck" { uv run pyright }
Invoke-Checked "3/6 Backend Pytest" { uv run pytest -v }
Invoke-Checked "4/6 OpenAPI -> TypeScript Kontrat Üretimi" {
    uv run crawl4ai-tracker export-openapi --output web/openapi.json
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    pnpm.cmd --dir web run gen:api
}
Invoke-Checked "5/6 AI Knowledge Vault Sync & Drift Kontrolü" { uv run python scripts/check_vault.py }
Invoke-Checked "6/6 Frontend Typecheck & Build" {
    pnpm.cmd --dir web run typecheck
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    pnpm.cmd --dir web run build
}

Write-Host "`nTüm 6 kontrol başarıyla geçti!" -ForegroundColor Green
