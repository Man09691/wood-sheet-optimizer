<#
.SYNOPSIS
    One-click native Windows launcher for WoodNest (FastAPI + Vite React UI).
.DESCRIPTION
    Starts the localhost-only FastAPI backend (127.0.0.1:8765) and Vite UI (127.0.0.1:5173)
    with a fresh cryptographically random per-session auth token. Zero WSL required.
#>

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$FrontendDir = Join-Path $RepoRoot "frontend"
$NodeModulesDir = Join-Path $FrontendDir "node_modules"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Python virtual environment not found at $PythonExe. Create .venv and install requirements.lock first."
    exit 1
}

$PyVersionOk = & $PythonExe -c "import sys; print(int(sys.version_info >= (3, 12)))"
if ($PyVersionOk -ne "1") {
    Write-Error "Python 3.12+ is required inside .venv."
    exit 1
}

if (-not (Test-Path $NodeModulesDir)) {
    Write-Host "Installing frontend dependencies (npm install)..." -ForegroundColor Yellow
    Push-Location $FrontendDir
    try {
        npm install
    } finally {
        Pop-Location
    }
}

# Generate a fresh 32+ char URL-safe per-session auth token
$Bytes = New-Object byte[] 24
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($Bytes)
$SessionToken = [Convert]::ToBase64String($Bytes).Replace("+", "-").Replace("/", "_").TrimEnd("=")

$env:WOODNEST_SESSION_TOKEN = $SessionToken
$env:VITE_WOODNEST_TOKEN = $SessionToken
$env:VITE_API_BASE_URL = "http://127.0.0.1:8765"

Write-Host ""
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "  WoodNest Local-First 2D Sheet Optimizer" -ForegroundColor Cyan
Write-Host "  Backend API : http://127.0.0.1:8765" -ForegroundColor Green
Write-Host "  Frontend UI : http://127.0.0.1:5173" -ForegroundColor Green
Write-Host "  Session Tok : $SessionToken" -ForegroundColor DarkGray
Write-Host "  Press Ctrl+C to stop both servers." -ForegroundColor Yellow
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host ""

$BackendProc = $null
$FrontendProc = $null

try {
    $BackendProc = Start-Process -FilePath $PythonExe `
        -ArgumentList "-m", "backend.main" `
        -WorkingDirectory $RepoRoot `
        -PassThru `
        -NoNewWindow

    $FrontendProc = Start-Process -FilePath "cmd.exe" `
        -ArgumentList "/c", "npm run dev" `
        -WorkingDirectory $FrontendDir `
        -PassThru `
        -NoNewWindow

    while ($true) {
        if ($BackendProc.HasExited) {
            Write-Warning "Backend process exited (code $($BackendProc.ExitCode))."
            break
        }
        if ($FrontendProc.HasExited) {
            Write-Warning "Frontend process exited (code $($FrontendProc.ExitCode))."
            break
        }
        Start-Sleep -Milliseconds 500
    }
} finally {
    Write-Host "`nStopping WoodNest processes..." -ForegroundColor Yellow
    if ($FrontendProc -and -not $FrontendProc.HasExited) {
        Stop-Process -Id $FrontendProc.Id -Force -ErrorAction SilentlyContinue
    }
    if ($BackendProc -and -not $BackendProc.HasExited) {
        Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue
    }
    # Clean up any orphaned node/vite child process on Windows if needed
    Get-CimInstance Win32_Process -Filter "Name='node.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like "*wood-nesting-test*vite*" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Write-Host "WoodNest stopped cleanly." -ForegroundColor Green
}
