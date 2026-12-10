#Requires -Version 5.1
<#
.SYNOPSIS
    One-time (and repeatable) developer setup for ExamPilot AI on Windows.

.DESCRIPTION
    1. Creates .venv with Python 3.12 and installs the locked dependencies (uv).
    2. Creates .env with random local passwords (never overwrites an existing one).
    3. Unless -SkipDatabase: installs the signed PostgreSQL 17 portable binaries
       into .localdb (about 390 MB download, Windows only), initialises a
       local cluster bound to 127.0.0.1, provisions roles/databases, applies
       migrations and loads the development seed.
    4. With -Flutter: generates the Flutter platform folders (requires Flutter).

    Safe to re-run: every step checks what already exists. Nothing is deleted.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts/setup.ps1
#>
[CmdletBinding()]
param(
    [switch]$SkipDatabase,
    [switch]$Flutter
)

. (Join-Path $PSScriptRoot 'lib/common.ps1')
Set-Location $script:RepoRoot

Write-Step 'Checking prerequisites'
if (-not (Test-Command 'uv')) {
    throw 'uv is not installed. Install it from https://docs.astral.sh/uv/ and re-run this script.'
}
$sac = Set-ExamPilotProcessEnvironment
Write-Note "Smart App Control: $sac"

Write-Step 'Python 3.12 virtual environment'
if (-not (Get-VenvPython)) {
    Invoke-Native 'uv' @('python', 'install', '3.12') 'Ensuring Python 3.12 is available (uv-managed)'
    $basePython = (& uv python find 3.12).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $basePython) { throw 'Could not locate Python 3.12 via uv.' }
    # The standard library venv uses Python's signed launcher, which Smart App
    # Control allows (uv's own venv launcher can be blocked).
    Invoke-Native $basePython @('-m', 'venv', '.venv') 'Creating .venv'
} else {
    Write-Note '.venv already exists'
}

Write-Step 'Installing locked dependencies'
Invoke-Native 'uv' @('sync', '--frozen')
$python = Get-RequiredVenvPython

Write-Step 'Local configuration (.env)'
if (Test-Path (Join-Path $script:RepoRoot '.env')) {
    Write-Note '.env already exists; left unchanged'
} else {
    Invoke-Native $python @('scripts/bootstrap_env.py')
}

if (-not $SkipDatabase) {
    Write-Step 'Local PostgreSQL 17 (127.0.0.1 only)'
    if ($script:IsWindowsHost) {
        Invoke-Native $python @('scripts/localdb.py', 'install-binaries')
        Set-ExamPilotProcessEnvironment | Out-Null
    }
    Invoke-Native $python @('scripts/localdb.py', 'init')   # no-op if already initialised
    Invoke-Native $python @('scripts/localdb.py', 'start')
    Invoke-Native $python @('scripts/localdb.py', 'provision')

    Write-Step 'Database migrations and development seed'
    Invoke-Native $python @('-m', 'alembic', '-c', 'backend/alembic.ini', 'upgrade', 'head')
    $env:PYTHONPATH = Join-Path $script:RepoRoot 'backend'
    Invoke-Native $python @('-m', 'app.cli', 'seed-dev')
} else {
    Write-Note 'Skipped database setup (-SkipDatabase).'
}

if ($Flutter) {
    Write-Step 'Flutter platform folders'
    & (Join-Path $PSScriptRoot 'flutter_bootstrap.ps1')
} elseif (-not (Test-Command 'flutter')) {
    Write-Note 'Flutter is not installed; the student app was not set up. See docs/WINDOWS_SETUP.md.'
}

Write-Step 'Setup complete'
Write-Note 'Start the API:  powershell -ExecutionPolicy Bypass -File scripts/start.ps1'
Write-Note 'Check tools:    powershell -ExecutionPolicy Bypass -File scripts/doctor.ps1'
