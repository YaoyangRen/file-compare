param([string]$Name = '')
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$buildPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $buildPython)) { throw 'Create .venv and install requirements first.' }
if (-not $Name) {
    $appVersion = & $buildPython -c 'from filecompare import __version__; print(__version__)'
    if ($LASTEXITCODE -ne 0) { throw 'Could not read app version.' }
    $Name = "FileCompare-$appVersion"
}
& $buildPython -m PyInstaller --noconfirm --clean --windowed --onefile --name $Name --icon assets/app.ico --add-data 'assets;assets' --add-data 'LICENSE;.' --add-data 'THIRD_PARTY_NOTICES.md;.' main.py
if ($LASTEXITCODE -ne 0) { throw 'Build failed.' }
