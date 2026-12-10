#Requires -Version 5.1
<#
.SYNOPSIS
    Runs the automated tests.

.DESCRIPTION
    Backend: pytest against the dedicated *_test database (the test suite
    refuses any database whose name does not end in _test).
    -Integration: also migrates/seeds the development database, starts the
    real API on a free port and runs the live HTTP tests.
    -Flutter: also runs `flutter test` (reported as SKIPPED, not passed, when
    Flutter is not installed).
    Exits non-zero if anything fails.
#>
[CmdletBinding()]
param(
    [switch]$Integration,
    [switch]$Flutter,
    [switch]$Coverage
)

. (Join-Path $PSScriptRoot 'lib/common.ps1')
Set-Location $script:RepoRoot
Set-ExamPilotProcessEnvironment | Out-Null
$python = Get-RequiredVenvPython
$flutterSkipped = $false

Write-Step 'Local PostgreSQL'
Invoke-Native $python @('scripts/localdb.py', 'start')

# Database tests must run, not silently skip.
$env:EXAMPILOT_REQUIRE_DB_TESTS = '1'

Write-Step 'Backend, AI engine and data pipeline tests'
$pytestArgs = @('-m', 'pytest', '-q')
if ($Coverage) {
    $pytestArgs += @('--cov=app', '--cov=ai_engine', '--cov=data_pipeline', '--cov-report=term-missing:skip-covered')
}
Invoke-Native $python $pytestArgs

if ($Integration) {
    Write-Step 'Live API integration check'
    Invoke-Native $python @('scripts/integration_check.py')
}

if ($Flutter) {
    Write-Step 'Flutter tests'
    if (Test-Command 'flutter') {
        Push-Location (Join-Path $script:RepoRoot 'apps/student_app')
        try {
            Invoke-Native 'flutter' @('pub', 'get')
            Invoke-Native 'flutter' @('test')
        } finally {
            Pop-Location
        }
    } else {
        $flutterSkipped = $true
        Write-Warning 'SKIPPED: Flutter is not installed, so Flutter tests did not run.'
    }
}

if ($flutterSkipped) {
    Write-Step 'Python tests passed; Flutter tests were SKIPPED (not run)'
} else {
    Write-Step 'All requested tests passed'
}
