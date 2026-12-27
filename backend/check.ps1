param([string]$DependencyRoot = (Split-Path -Parent $PSScriptRoot))
$ErrorActionPreference = 'Stop'
$python = (Resolve-Path -LiteralPath (Join-Path $DependencyRoot 'backend\.venv\Scripts\python.exe')).Path

function Invoke-BackendCheck {
    param([string[]]$Arguments)
    Write-Host "Django $Arguments"
    & $python -B -X utf8 backend/manage.py @Arguments --settings=web.check_settings
    if ($LASTEXITCODE -ne 0) { throw "Django $Arguments failed (exit $LASTEXITCODE)" }
}

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    Invoke-BackendCheck -Arguments @('check')
    Invoke-BackendCheck -Arguments @('makemigrations', '--check', '--dry-run')
    Invoke-BackendCheck -Arguments @('test', 'interface', 'data', '--noinput')
} finally {
    Pop-Location
}
