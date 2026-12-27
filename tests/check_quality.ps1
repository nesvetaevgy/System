[CmdletBinding()]
param([switch]$WithBrowser)

$ErrorActionPreference = 'Stop'
function Invoke-QualityCheck {
    param([string]$Program, [string[]]$Arguments)
    Write-Host ">> $Program $Arguments"
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Program $Arguments failed (exit $LASTEXITCODE)"
    }
}

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $python = '.\backend\.venv\Scripts\python.exe'
    $django = @('-X', 'utf8', 'backend/manage.py')
    Invoke-QualityCheck $python ($django + 'check')
    Invoke-QualityCheck $python ($django + 'makemigrations', '--check', '--dry-run')
    Invoke-QualityCheck $python ($django + 'test', 'interface', 'data')
    Invoke-QualityCheck $python @('-X', 'utf8', '-m', 'unittest', 'test_launch_journal')

    Push-Location .\frontend
    try {
        Invoke-QualityCheck .\node_modules\.bin\tsc.cmd @('--noEmit')
        Invoke-QualityCheck .\node_modules\.bin\eslint.cmd @('src', '--ext', '.tsx,.ts', '--max-warnings', '0')
        Invoke-QualityCheck npm.cmd @('test', '--', '--watchAll=false', '--runInBand')
    } finally {
        Pop-Location
    }
    if ($WithBrowser) {
        Invoke-QualityCheck $python @('-X', 'utf8', 'tests/check_table.py')
    }
} finally {
    Pop-Location
}
