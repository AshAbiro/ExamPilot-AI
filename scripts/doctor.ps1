#Requires -Version 5.1
<#
.SYNOPSIS
    Reports which development tools are installed and whether the local stack
    is healthy. Read-only: it never installs or changes anything.

.DESCRIPTION
    Exit code 0 when everything needed for backend development is present,
    1 otherwise. Missing Flutter/Android/Docker tools are reported as
    warnings because backend work does not need them.
#>
[CmdletBinding()]
param()

. (Join-Path $PSScriptRoot 'lib/common.ps1')
Set-Location $script:RepoRoot
$sac = Set-ExamPilotProcessEnvironment

$results = New-Object System.Collections.Generic.List[object]

function Add-Result([string]$Area, [string]$Item, [string]$Status, [string]$Detail, [bool]$Required) {
    $results.Add([pscustomobject]@{
            Area = $Area; Item = $Item; Status = $Status; Detail = $Detail; Required = $Required
        })
}

function Get-FirstLine([string]$Command, [string[]]$Arguments) {
    # Some tools (java -version) print to stderr; do not treat that as fatal.
    $ErrorActionPreference = 'Continue'
    try {
        # Collect all output first: stopping the pipeline early would lose
        # the exit code.
        $output = @(& $Command @Arguments 2>&1)
        if ($LASTEXITCODE -ne 0 -or $output.Count -eq 0) { return $null }
        return "$($output[0])".Trim()
    } catch {
        return $null
    }
}

function Test-Tool([string]$Area, [string]$Name, [string[]]$VersionArgs, [bool]$Required, [string]$Hint) {
    if (Test-Command $Name) {
        $version = Get-FirstLine $Name $VersionArgs
        if ($version) {
            Add-Result $Area $Name 'OK' $version $Required
        } else {
            Add-Result $Area $Name 'ERROR' "found but did not run (blocked?). $Hint" $Required
        }
    } else {
        Add-Result $Area $Name 'MISSING' $Hint $Required
    }
}

# --- System ---------------------------------------------------------------
$os = [System.Environment]::OSVersion.VersionString
Add-Result 'System' 'OS' 'INFO' $os $false
Add-Result 'System' 'Smart App Control' 'INFO' $sac $false
try {
    $drive = Get-PSDrive -Name ((Get-Item $script:RepoRoot).PSDrive.Name)
    $freeGb = [math]::Round($drive.Free / 1GB, 1)
    $status = 'OK'
    if ($freeGb -lt 5) { $status = 'WARN' }
    Add-Result 'System' 'Free disk' $status "$freeGb GB (Flutter + Android SDK need about 15 GB)" $false
} catch {
    Add-Result 'System' 'Free disk' 'INFO' 'unknown' $false
}

# --- Backend --------------------------------------------------------------
Test-Tool 'Backend' 'git' @('--version') $true 'https://git-scm.com/'
Test-Tool 'Backend' 'uv' @('--version') $true 'https://docs.astral.sh/uv/'
Test-Tool 'Backend' 'node' @('--version') $false 'Pyright downloads its own Node.js if missing.'

$python = Get-VenvPython
if ($python) {
    $version = Get-FirstLine $python @('--version')
    if ($version -and $version -match '3\.12') {
        Add-Result 'Backend' '.venv' 'OK' $version $true
    } elseif ($version) {
        Add-Result 'Backend' '.venv' 'WARN' "$version (expected 3.12)" $true
    } else {
        Add-Result 'Backend' '.venv' 'ERROR' 'python.exe did not run' $true
    }
    $imports = Get-FirstLine $python @('-c', 'import fastapi, sqlalchemy, psycopg, alembic; print(''imports ok, psycopg implementation:'', psycopg.pq.__impl__)')
    if ($imports) {
        Add-Result 'Backend' 'Dependencies' 'OK' $imports $true
    } else {
        Add-Result 'Backend' 'Dependencies' 'ERROR' 'import failed: run scripts/setup.ps1' $true
    }
} else {
    Add-Result 'Backend' '.venv' 'MISSING' 'run scripts/setup.ps1' $true
}

if (Test-Path (Join-Path $script:RepoRoot '.env')) {
    Add-Result 'Backend' '.env' 'OK' 'present (contents not shown)' $true
} else {
    Add-Result 'Backend' '.env' 'MISSING' 'run scripts/setup.ps1' $true
}

if ($python) {
    $dbStatus = Get-FirstLine $python @('scripts/localdb.py', 'status')
    if ($dbStatus -and $dbStatus.StartsWith('running')) {
        Add-Result 'Backend' 'Local PostgreSQL' 'OK' $dbStatus $false
    } else {
        Add-Result 'Backend' 'Local PostgreSQL' 'WARN' 'not running (scripts/start.ps1 starts it)' $false
    }
}

try {
    $ready = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/ready' -TimeoutSec 3
    Add-Result 'Backend' 'API :8000' 'OK' "ready: $($ready.status)" $false
} catch {
    Add-Result 'Backend' 'API :8000' 'INFO' 'not running or not ready' $false
}

# --- Mobile / desktop app -------------------------------------------------
Test-Tool 'App' 'flutter' @('--version') $false 'Install Flutter stable (docs/WINDOWS_SETUP.md).'
Test-Tool 'App' 'dart' @('--version') $false 'Ships with Flutter.'
Test-Tool 'App' 'java' @('-version') $false 'JDK 17 for Android builds.'
if ($env:ANDROID_HOME -or $env:ANDROID_SDK_ROOT) {
    $sdk = $env:ANDROID_HOME
    if (-not $sdk) { $sdk = $env:ANDROID_SDK_ROOT }
    Add-Result 'App' 'Android SDK' 'OK' $sdk $false
} else {
    Add-Result 'App' 'Android SDK' 'MISSING' 'Install Android Studio (docs/ANDROID_SETUP.md).' $false
}
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
if ($script:IsWindowsHost -and (Test-Path $vswhere)) {
    $vs = & $vswhere -latest -requires Microsoft.VisualStudio.Workload.NativeDesktop -property displayName
    if ($vs) {
        Add-Result 'App' 'Visual Studio (C++ desktop)' 'OK' "$vs" $false
    } else {
        Add-Result 'App' 'Visual Studio (C++ desktop)' 'MISSING' 'Needed for Windows builds.' $false
    }
} else {
    Add-Result 'App' 'Visual Studio (C++ desktop)' 'MISSING' 'Needed for Windows builds.' $false
}
Add-Result 'App' 'iOS builds' 'INFO' 'Require macOS with Xcode (CI uses a macOS runner).' $false

# --- Containers -----------------------------------------------------------
Test-Tool 'Containers' 'docker' @('--version') $false 'Optional: Docker Desktop for the compose stack.'

# --- Report ---------------------------------------------------------------
$results | Format-Table -AutoSize Area, Item, Status, Detail | Out-String -Width 200 | Write-Host

$blocking = @($results | Where-Object { $_.Required -and $_.Status -ne 'OK' })
if ($blocking.Count -gt 0) {
    Write-Host "Backend development is NOT ready: $($blocking.Count) required item(s) need attention." -ForegroundColor Yellow
    exit 1
}
Write-Host 'Backend development prerequisites are in place.' -ForegroundColor Green
exit 0
