if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example (synthetic local-dev defaults)."
}

docker compose up --build
