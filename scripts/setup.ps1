# Installation depuis zéro (PowerShell). Usage : .\scripts\setup.ps1
# Si l'exécution des scripts est bloquée : Set-ExecutionPolicy -Scope Process Bypass
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not (Test-Path ".venv")) {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { Write-Error "Python 3.12 introuvable (py -3.12)"; exit 1 }
}
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python -m pip install -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python -m pip install -e . --no-deps
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Installation terminée. Lancez : .\scripts\check.ps1"
