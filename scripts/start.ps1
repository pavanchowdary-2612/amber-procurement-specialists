param([int]$Port = 8010)
. (Join-Path $PSScriptRoot 'python.ps1')
$repoRoot = Split-Path $PSScriptRoot -Parent
$pythonExe = Get-ProjectPython
$env:PYTHONPATH = Join-Path $repoRoot 'src'
Push-Location $repoRoot
try { & $pythonExe -m amber_agents.cli serve --host 127.0.0.1 --port $Port; exit $LASTEXITCODE }
finally { Pop-Location }
