Write-Host "Starting ViralClip Studio (Backend + Frontend)..." -ForegroundColor Cyan

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendDir = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"
$venvPython = Join-Path $backendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Error "Backend venv not found at $venvPython"
    exit 1
}

$backendListening = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($backendListening) {
    Write-Host "Backend API already listening on http://127.0.0.1:8000" -ForegroundColor Yellow
} else {
    $backendJob = Start-Process -FilePath $venvPython -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8000" -WorkingDirectory $backendDir -PassThru
    Write-Host "Started Backend API at http://127.0.0.1:8000 (PID $($backendJob.Id))" -ForegroundColor Green
}

$frontendListening = Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue
if ($frontendListening) {
    Write-Host "Frontend UI already listening on http://localhost:5173" -ForegroundColor Yellow
} else {
    $frontendJob = Start-Process -FilePath "npm.cmd" -ArgumentList "run dev" -WorkingDirectory $frontendDir -PassThru
    Write-Host "Started Frontend UI at http://localhost:5173 (PID $($frontendJob.Id))" -ForegroundColor Green
}

Start-Sleep -Seconds 2
try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 5
    Write-Host "Health check OK (FFmpeg=$($health.ffmpeg), libass=$($health.libass))" -ForegroundColor Cyan
} catch {
    Write-Host "Backend still warming up — open http://localhost:5173 shortly." -ForegroundColor Yellow
}

Write-Host "Open ViralClip Studio in Chrome: http://localhost:5173" -ForegroundColor Green
