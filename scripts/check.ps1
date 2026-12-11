# Commande unique « tout tester » (PowerShell) : analyse, format, tests rapides.
# Usage : .\scripts\check.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$python = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }

& $python -m ruff check .
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python -m ruff format --check .
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python -m pytest
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Tout est vert."
