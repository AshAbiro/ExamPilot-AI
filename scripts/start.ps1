#Requires -Version 5.1
<#
.SYNOPSIS
    Starts the local PostgreSQL server (if needed) and runs the API in the foreground.

.DESCRIPTION
    Applies pending migrations first (non-destructive: `alembic upgrade head`
    only moves forward). Stop the API with Ctrl+C; stop PostgreSQL with
    scripts/stop.ps1.

.PARAMETER Port
    API port (default 8000). The API binds to 127.0.0.1 unless -Lan is given.

.PARAMETER Lan
    Bind to 0.0.0.0 so a phone on the same network can reach the API. Only use
    on a trusted network.
#>
[CmdletBinding()]
param(
    [int]$Port = 8000,
    [switch]$Lan,
    [switch]$NoReload,
    [switch]$SkipMigrations
)

. (Join-Path $PSScriptRoot 'lib/common.ps1')
Set-Location $script:RepoRoot
Set-ExamPilotProcessEnvironment | Out-Null
$python = Get-RequiredVenvPython

if (-not (Test-Path (Join-Path $script:RepoRoot '.env'))) {
    throw '.env is missing. Run scripts/setup.ps1 first.'
}

Write-Step 'Local PostgreSQL'
Invoke-Native $python @('scripts/localdb.py', 'start')

if (-not $SkipMigrations) {
    Write-Step 'Applying migrations (upgrade only)'
    Invoke-Native $python @('-m', 'alembic', '-c', 'backend/alembic.ini', 'upgrade', 'head')
}

$bindHost = '127.0.0.1'
if ($Lan) {
    $bindHost = '0.0.0.0'
    Write-Warning 'Binding to 0.0.0.0: the API is reachable from your local network.'
}

$arguments = @('-m', 'uvicorn', 'app.main:create_app', '--factory', '--app-dir', 'backend',
    '--host', $bindHost, '--port', "$Port")
if (-not $NoReload) {
    $arguments += @('--reload', '--reload-dir', 'backend/app')
}

Write-Step "Starting ExamPilot API on http://${bindHost}:$Port (Ctrl+C to stop)"
Write-Note "Docs: http://127.0.0.1:$Port/docs   Readiness: http://127.0.0.1:$Port/ready"
& $python @arguments
if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne $null) {
    throw "The API exited with code $LASTEXITCODE"
}
