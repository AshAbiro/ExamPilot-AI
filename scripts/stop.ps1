#Requires -Version 5.1
<#
.SYNOPSIS
    Stops the local PostgreSQL server, or the Docker stack with -Docker.

.DESCRIPTION
    Never deletes data. The Docker path runs `docker compose stop` (containers
    are kept) and never `down -v`. The database volume is external and is not
    touched. The API started by scripts/start.ps1 runs in the foreground:
    stop it with Ctrl+C in its terminal.
#>
[CmdletBinding()]
param(
    [switch]$Docker
)

. (Join-Path $PSScriptRoot 'lib/common.ps1')
Set-Location $script:RepoRoot

if ($Docker) {
    if (-not (Test-Command 'docker')) { throw 'Docker is not installed.' }
    Write-Step 'Stopping Docker containers (data is kept)'
    Invoke-Native 'docker' @('compose', 'stop')
    return
}

Set-ExamPilotProcessEnvironment | Out-Null
$python = Get-RequiredVenvPython
Write-Step 'Stopping local PostgreSQL (data is kept)'
Invoke-Native $python @('scripts/localdb.py', 'stop')
