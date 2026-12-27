[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root 'backend\.venv\Scripts\pythonw.exe'
$entry = Join-Path $PSScriptRoot 'launch_journal.py'
$icon = Join-Path $PSScriptRoot 'journal.ico'
foreach ($file in $python, $entry, $icon) {
    if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Нет файла $file" }
}

$desktop = [Environment]::GetFolderPath('DesktopDirectory')
$link = Join-Path $desktop 'Журнал.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($link)
$shortcut.TargetPath = $python
$shortcut.Arguments = '"' + $entry + '"'
$shortcut.WorkingDirectory = $root
$shortcut.IconLocation = "$icon,0"
$shortcut.Description = 'Открыть электронный журнал'
$shortcut.Save()

$result = $shell.CreateShortcut($link)
if ($result.TargetPath -ne $python -or $result.Arguments -ne $shortcut.Arguments -or
    $result.WorkingDirectory -ne $root -or ($result.IconLocation -split ',')[0] -ne $icon) {
    throw 'Проверьте параметры ярлыка Журнал.'
}
Write-Host "Ярлык готов: $link"
