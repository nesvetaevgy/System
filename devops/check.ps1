param(
    [string]$Python = (Join-Path $PSScriptRoot '..\backend\.venv\Scripts\python.exe')
)

$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    & $Python -X utf8 -m unittest -v devops.test_launch
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
