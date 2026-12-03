# Ejecutar desde la raíz del proyecto con Docker Desktop y Python 3.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
docker compose up -d --build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python verify.py --recreate
exit $LASTEXITCODE
