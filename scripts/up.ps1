# Start the whole platform on Windows (same as `make up`).
#   powershell -ExecutionPolicy Bypass -File scripts/up.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    $salt = -join ((1..32) | ForEach-Object { "{0:x2}" -f (Get-Random -Maximum 256) })
    $jwt = -join ((1..32) | ForEach-Object { "{0:x2}" -f (Get-Random -Maximum 256) })
    (Get-Content ".env") -replace '^SILVER_SALT=$', "SILVER_SALT=$salt" -replace '^JWT_SECRET=$', "JWT_SECRET=$jwt" |
        Set-Content ".env" -Encoding utf8
    Write-Host "Created .env with a random SILVER_SALT and JWT_SECRET. Change the demo passwords in it if you like."
}

docker compose up -d --build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "Platform is starting. Open http://localhost  (API docs: http://localhost/api/docs)"
Write-Host "Log in with DEMO_EMAIL / DEMO_PASSWORD from .env. Grafana: http://localhost:3000  Airflow: http://localhost:8080"
