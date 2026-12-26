<#
.SYNOPSIS
    Installs the RVKS_WEB Gitleaks pre-commit hook on Windows.
.DESCRIPTION
    Verifies Git repository root and Gitleaks availability, then installs
    the pre-commit hook into .git/hooks/pre-commit.
#>

$ErrorActionPreference = "Stop"

# Verify we are inside a Git repository
$gitRoot = git rev-parse --show-toplevel 2>$null
if (-not $gitRoot) {
    Write-Error "Not inside a Git repository. Run this script from within the RVKS_WEB repository."
    exit 1
}

# Verify Gitleaks is available
$gitleaksCmd = Get-Command gitleaks -ErrorAction SilentlyContinue
if (-not $gitleaksCmd) {
    Write-Warning "gitleaks is not currently found on PATH."
    Write-Host "Install it on Windows using: winget install --id Gitleaks.Gitleaks -e"
    Write-Host "Re-run this script after restarting your terminal."
    exit 1
}

$version = & gitleaks version
Write-Host "[OK] Found Gitleaks $version at $($gitleaksCmd.Source)"

$sourceHook = Join-Path $gitRoot "scripts\pre-commit.sh"
if (-not (Test-Path $sourceHook)) {
    Write-Error "Missing hook template at: $sourceHook"
    exit 1
}

$hooksDir = Join-Path $gitRoot ".git\hooks"
if (-not (Test-Path $hooksDir)) {
    New-Item -ItemType Directory -Path $hooksDir -Force | Out-Null
}

$targetHook = Join-Path $hooksDir "pre-commit"
Copy-Item -Path $sourceHook -Destination $targetHook -Force

Write-Host "[OK] Installed pre-commit hook at: $targetHook"
Write-Host "[OK] Every commit will now be scanned with Gitleaks (--redact) and blocked on detected secrets or sensitive files."
