# Arranca backend (FastAPI en :8000) y frontend (Vite en :5173)
# Requisitos: backend/.venv creado, modelos descargados, Ollama corriendo.

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"

Start-Process -FilePath "$Backend\.venv\Scripts\python.exe" `
  -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000" `
  -WorkingDirectory $Backend -WindowStyle Hidden

Start-Process -FilePath "npm.cmd" `
  -ArgumentList "run", "dev", "--", "--host" `
  -WorkingDirectory $Frontend -WindowStyle Hidden

Write-Host "Backend:  http://localhost:8000  (docs en /docs)"
Write-Host "Frontend: http://localhost:5173"
