# Shared helpers for the ExamPilot PowerShell scripts (Windows PowerShell 5.1+).
# Dot-source it:  . (Join-Path $PSScriptRoot 'lib/common.ps1')

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$script:RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$script:IsWindowsHost = ($env:OS -eq 'Windows_NT')

function Write-Step([string]$Message) {
    Write-Host ''
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Write-Note([string]$Message) {
    Write-Host "    $Message"
}

function Get-VenvPython {
    $candidates = @(
        (Join-Path $script:RepoRoot '.venv\Scripts\python.exe'),
        (Join-Path $script:RepoRoot '.venv/bin/python')
    )
    foreach ($candidate in $candidates) {
        if (Test-Path $candidate) { return $candidate }
    }
    return $null
}

function Get-RequiredVenvPython {
    $python = Get-VenvPython
    if (-not $python) {
        throw 'The .venv virtual environment is missing. Run scripts/setup.ps1 first.'
    }
    return $python
}

# Runs a native command and throws if it fails (PowerShell 5.1 does not do
# this for native executables on its own).
function Invoke-Native {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$Arguments = @(),
        [string]$Description = ''
    )
    if ($Description) { Write-Note $Description }
    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        $name = Split-Path -Leaf $FilePath
        throw "$name $($Arguments -join ' ') failed with exit code $LASTEXITCODE"
    }
}

# Windows Smart App Control blocks unsigned native binaries (some Python
# wheels' DLLs, launcher .exe files). Returns 'on', 'evaluation', 'off' or
# 'unknown'.
function Get-SmartAppControlState {
    if (-not $script:IsWindowsHost) { return 'off' }
    try {
        $value = (Get-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy' `
                -Name 'VerifiedAndReputablePolicyState' -ErrorAction Stop).VerifiedAndReputablePolicyState
        switch ($value) {
            0 { return 'off' }
            1 { return 'on' }
            2 { return 'evaluation' }
            default { return 'unknown' }
        }
    } catch {
        return 'unknown'
    }
}

# Process-level environment used by every script:
#  * the signed PostgreSQL client library on PATH (psycopg's pure-Python
#    fallback loads it when the binary wheel is blocked),
#  * SQLAlchemy without C extensions, built from source when SAC is active.
function Set-ExamPilotProcessEnvironment {
    $pgBin = Join-Path $script:RepoRoot '.localdb\pgsql\bin'
    if ((Test-Path $pgBin) -and (($env:PATH -split ';') -notcontains $pgBin)) {
        $env:PATH = "$pgBin;$env:PATH"
    }
    $sac = Get-SmartAppControlState
    if ($sac -eq 'on' -or $sac -eq 'evaluation') {
        $env:UV_NO_BINARY_PACKAGE = 'sqlalchemy'
        $env:DISABLE_SQLALCHEMY_CEXT = '1'
    }
    return $sac
}

function Test-Command([string]$Name) {
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}
