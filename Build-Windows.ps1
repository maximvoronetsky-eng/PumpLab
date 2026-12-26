$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Check-Exit { if ($LASTEXITCODE -ne 0) { throw "Build command failed, exit code $LASTEXITCODE" } }
if (-not [Environment]::Is64BitOperatingSystem) { throw 'Windows x64 required' }
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw 'Build machine needs Python 3.13 x64 (py launcher). End users do not need Python.' }
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw 'Build machine needs Node.js 22 LTS. End users do not need Node.js.' }
py -3.13 -m venv .venv; Check-Exit
$Python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
& $Python -m pip install --upgrade pip; Check-Exit
& $Python -m pip install --only-binary=:all: -r requirements-windows.txt; Check-Exit
# npm is used only on the Windows BUILD machine, never at application startup.
npm.cmd install --ignore-scripts --no-audit --no-fund; Check-Exit
node build.cjs; Check-Exit
& $Python build_windows.py; Check-Exit
Write-Host 'READY: desktop\release\PumpLab-Portable-Windows-x64.zip'
