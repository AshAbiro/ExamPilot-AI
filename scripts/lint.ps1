#Requires -Version 5.1
<#
.SYNOPSIS
    Formatting, lint and static type checks (the same checks CI runs).

.PARAMETER Fix
    Apply formatting and safe automatic fixes instead of only checking.
#>
[CmdletBinding()]
param(
    [switch]$Fix
)

. (Join-Path $PSScriptRoot 'lib/common.ps1')
Set-Location $script:RepoRoot
Set-ExamPilotProcessEnvironment | Out-Null
$python = Get-RequiredVenvPython
$flutterSkipped = $false

Write-Step 'Ruff format'
if ($Fix) {
    Invoke-Native $python @('-m', 'ruff', 'format', '.')
} else {
    Invoke-Native $python @('-m', 'ruff', 'format', '--check', '.')
}

Write-Step 'Ruff lint'
if ($Fix) {
    Invoke-Native $python @('-m', 'ruff', 'check', '--fix', '.')
} else {
    Invoke-Native $python @('-m', 'ruff', 'check', '.')
}

Write-Step 'Pyright (strict)'
Invoke-Native $python @('-m', 'pyright')

Write-Step 'Source registry validation'
Invoke-Native $python @('-m', 'data_pipeline.source_registry', 'validate')

Write-Step 'Flutter analyze and format'
if (Test-Command 'flutter') {
    Push-Location (Join-Path $script:RepoRoot 'apps/student_app')
    try {
        Invoke-Native 'flutter' @('pub', 'get')
        if ($Fix) {
            Invoke-Native 'dart' @('format', 'lib', 'test', 'integration_test')
        } else {
            Invoke-Native 'dart' @('format', '--output=none', '--set-exit-if-changed', 'lib', 'test', 'integration_test')
        }
        Invoke-Native 'flutter' @('analyze')
    } finally {
        Pop-Location
    }
} else {
    $flutterSkipped = $true
    Write-Warning 'SKIPPED: Flutter is not installed, so the Flutter app was not analyzed.'
}

if ($flutterSkipped) {
    Write-Step 'Python checks passed; Flutter checks were SKIPPED (not run)'
} else {
    Write-Step 'All lint checks passed'
}
