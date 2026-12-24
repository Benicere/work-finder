# Setup script para Windows PowerShell (equivalente a `make install`)
Write-Host "=== Job Bot - Setup ===" -ForegroundColor Cyan

# 0) Verificar uv
Write-Host "`n[1/3] Verificando uv..." -ForegroundColor Yellow
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "[X] uv no está instalado. Instalalo desde https://docs.astral.sh/uv/ y volvé a correr este script." -ForegroundColor Red
    exit 1
}

# 1) Dependencias (crea el .venv y resuelve desde pyproject.toml / uv.lock)
Write-Host "[2/3] Instalando dependencias con uv..." -ForegroundColor Yellow
uv sync

# 2) Archivos de configuración
Write-Host "[3/3] Preparando configuración..." -ForegroundColor Yellow
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "[!] Se creó .env con Ollama como backend (qwen3:8b)." -ForegroundColor Green
    Write-Host "    Para usar Claude API: editá AI_BACKEND=claude y agregá tu ANTHROPIC_API_KEY." -ForegroundColor White
}
if (-not (Test-Path "config/profile.yaml")) {
    Copy-Item "config/profile.example.yaml" "config/profile.yaml"
    Write-Host "[!] Se creó config/profile.yaml desde la plantilla. Completá tus datos (CV + búsqueda)." -ForegroundColor Green
}

Write-Host "`n=== Setup completo ===" -ForegroundColor Green
Write-Host "Próximos pasos:" -ForegroundColor White
Write-Host "  1. Completá config/profile.yaml con tus datos (CV y keywords)" -ForegroundColor White
Write-Host "  2. Configurá el backend de IA en .env (Ollama por defecto, o Claude API)" -ForegroundColor White
Write-Host "  3. Buscar empleos:        uv run python main.py search" -ForegroundColor White
Write-Host "  4. Ver resultados:        uv run python main.py results" -ForegroundColor White
Write-Host "  5. Ver una cover letter:  uv run python main.py show 1" -ForegroundColor White
Write-Host "  6. Exportar a Markdown:   uv run python main.py export" -ForegroundColor White
Write-Host "`nLas ofertas salen de las APIs y feeds públicos de las bolsas de empleo." -ForegroundColor DarkGray
