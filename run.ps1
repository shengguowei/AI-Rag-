$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $MyInvocation.MyCommand.Path)

if (-not (Test-Path "data/chunks.jsonl")) {
  throw "data/chunks.jsonl is missing. Please check the repository."
}

if (-not (Test-Path "data/index/manifest.json")) {
  Write-Host "First run: building index (5-10 minutes, ~90MB embedding model)..." -ForegroundColor Cyan
  python -m kbrag build
}

Write-Host "Demo: http://127.0.0.1:8000" -ForegroundColor Green
python -m kbrag serve
