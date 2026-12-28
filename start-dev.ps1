# Run from any directory: powershell -ExecutionPolicy Bypass -File .\start-dev.ps1
[CmdletBinding()]
param(
    [ValidateRange(1, 65535)]
    [int]$DatabasePort = 55432
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function New-RandomHex([int]$ByteCount) {
    $bytes = New-Object byte[] $ByteCount
    $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($bytes) } finally { $random.Dispose() }
    return ([BitConverter]::ToString($bytes)).Replace('-', '').ToLowerInvariant()
}

Push-Location $PSScriptRoot
try {
    foreach ($command in @('docker', 'node', 'npm.cmd')) {
        if (-not (Get-Command $command -ErrorAction SilentlyContinue)) {
            throw "Missing $command. Install Docker Desktop and Node.js, then try again."
        }
    }

    & docker info *> $null
    if ($LASTEXITCODE -ne 0) {
        throw 'Start Docker Desktop, wait for its Linux engine to be ready, then run this script again.'
    }
    & docker compose version
    if ($LASTEXITCODE -ne 0) { throw 'Docker Compose is unavailable. Update Docker Desktop.' }

    $envPath = Join-Path $PSScriptRoot 'backend\.env'
    if (-not (Test-Path -LiteralPath $envPath)) {
        $secret = New-RandomHex 48
        $adminPassword = New-RandomHex 12
        $settings = Get-Content -LiteralPath 'backend\.env.example' -Raw
        $settings = $settings -replace '(?m)^AUTH_MODE=.*$', 'AUTH_MODE=local'
        $settings = $settings -replace '(?m)^SECRET_KEY=.*$', "SECRET_KEY=$secret"
        $settings = $settings -replace '(?m)^BOOTSTRAP_ADMIN_PASSWORD=.*$', "BOOTSTRAP_ADMIN_PASSWORD=$adminPassword"
        Set-Content -LiteralPath $envPath -Value $settings -Encoding UTF8
        Write-Host "Created backend/.env with local password sign-in."
        Write-Host "Administrator email: admin@borek.test"
        Write-Host "Administrator password: $adminPassword"
        Write-Host 'Save this password; it is also stored in backend/.env.'
    }

    # Older local setups use a dev picker that the current login page no longer renders.
    $settings = Get-Content -LiteralPath $envPath -Raw
    if ($settings -match '(?m)^AUTH_MODE=dev[^\S\r\n]*\r?$' -and $settings -match '(?m)^ENVIRONMENT=local[^\S\r\n]*\r?$') {
        $settings = $settings -replace '(?m)^AUTH_MODE=dev[^\S\r\n]*\r?$', 'AUTH_MODE=local'
        foreach ($entry in @(
            @{ Name = 'SECRET_KEY'; Value = (New-RandomHex 48) },
            @{ Name = 'BOOTSTRAP_ADMIN_PASSWORD'; Value = (New-RandomHex 12) }
        )) {
            $pattern = '(?m)^' + $entry.Name + '=([^\r\n]*)'
            if ($settings -notmatch $pattern) {
                $settings += "`r`n$($entry.Name)=$($entry.Value)`r`n"
            } elseif ([string]::IsNullOrWhiteSpace($Matches[1])) {
                $settings = $settings -replace $pattern, "$($entry.Name)=$($entry.Value)"
            }
        }
        Set-Content -LiteralPath $envPath -Value $settings -Encoding UTF8
        Write-Host 'Enabled local password sign-in. Administrator credentials are in backend/.env.'
    }

    # Only the host port changes; the API still reaches db:5432 inside Docker.
    $env:DB_HOST_PORT = "$DatabasePort"
    Write-Host "PostgreSQL host port: $DatabasePort"
    Write-Host 'Starting PostgreSQL and the backend (first build may take several minutes)...'
    & docker compose up -d --build db api
    if ($LASTEXITCODE -ne 0) { throw 'Backend startup failed. Check the Docker output above.' }

    Write-Host 'Waiting for the API and database...'
    $ready = $false
    $deadline = (Get-Date).AddMinutes(3)
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-RestMethod -Uri 'http://localhost:8000/ready' -TimeoutSec 3
            if ($response.status -eq 'ready') { $ready = $true; break }
        } catch { }
        Start-Sleep -Seconds 2
    }
    if (-not $ready) {
        & docker compose logs --tail 80 api
        throw 'The API did not become ready. Review the backend logs above.'
    }

    Set-Location (Join-Path $PSScriptRoot 'frontend')
    if (-not (Test-Path -LiteralPath 'node_modules')) {
        Write-Host 'Installing frontend dependencies...'
        & npm.cmd ci
        if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed.' }
    }

    Write-Host ''
    Write-Host 'Frontend: http://localhost:3000'
    Write-Host 'API docs: http://localhost:8000/docs'
    Write-Host 'Press Ctrl+C to stop the frontend. The backend and database keep running.'
    Write-Host 'To stop those too, run docker compose down from the repository root.'
    & npm.cmd run dev -- --host 127.0.0.1 --strictPort
    if ($LASTEXITCODE -ne 0) { throw 'Frontend stopped with an error. Review the output above.' }
} finally {
    Pop-Location
}

