# ==============================================================================
# Helper Script to Push Capstone 1 to GitHub
# Repository: https://github.com/AnuradhaSunkara27/capstone1
# ==============================================================================

Write-Host "==================================================================" -ForegroundColor Cyan
Write-Host " Pushing Distributed RAG Pipeline to GitHub..." -ForegroundColor Cyan
Write-Host " Target: https://github.com/AnuradhaSunkara27/capstone1" -ForegroundColor Cyan
Write-Host "==================================================================" -ForegroundColor Cyan

git branch -M main
git remote set-url origin https://github.com/AnuradhaSunkara27/capstone1.git

Write-Host "`nExecuting: git push -u origin main..." -ForegroundColor Yellow
git push -u origin main

if ($LASTEXITCODE -eq 0) {
    Write-Host "`n[SUCCESS] Successfully pushed all code to https://github.com/AnuradhaSunkara27/capstone1!" -ForegroundColor Green
} else {
    Write-Host "`n[NOTICE] If you need a Personal Access Token (PAT):" -ForegroundColor Yellow
    Write-Host "  1. Go to https://github.com/settings/tokens (Generate new token classic with 'repo' scope)" -ForegroundColor Gray
    Write-Host "  2. Run:" -ForegroundColor Gray
    Write-Host "     git push -u https://<YOUR_TOKEN>@github.com/AnuradhaSunkara27/capstone1.git main" -ForegroundColor Cyan
}
