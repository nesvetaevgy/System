[CmdletBinding()]
param(
    [ValidatePattern('^[a-zA-Z0-9-]+\.ngrok-free\.(dev|app)$')]
    [string]$Domain
)

$ErrorActionPreference = 'Stop'
$ngrok = Join-Path $env:LOCALAPPDATA 'Programs\ngrok\ngrok.exe'
if (!(Test-Path -LiteralPath $ngrok -PathType Leaf)) {
    $ngrok = (Get-Command ngrok.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
}

$tunnel = [Threading.Mutex]::new($false, 'Local\SchoolJournalTunnel')
if (!$tunnel.WaitOne(0)) {
    $tunnel.Dispose()
    throw 'Туннель журнала уже запущен. Для остановки нажмите Ctrl+C в его окне.'
}
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    & .\backend\.venv\Scripts\python.exe -X utf8 -m launcher.check_gateway
    if ($LASTEXITCODE -ne 0) { throw 'Проверка шлюза не пройдена. Туннель не запущен.' }
    $options = @('http', '127.0.0.1:8088', '--inspect=false')
    if ($Domain) { $options += "--url=https://$Domain" }
    Write-Host 'Откройте на телефоне адрес https из строки Forwarding. Для остановки нажмите Ctrl+C.'
    & $ngrok @options
    if ($LASTEXITCODE -ne 0) { throw "ngrok завершился с кодом $LASTEXITCODE" }
} finally {
    Pop-Location
    $tunnel.ReleaseMutex()
    $tunnel.Dispose()
}
