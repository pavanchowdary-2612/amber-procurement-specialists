. (Join-Path $PSScriptRoot 'python.ps1')
$repoRoot = Split-Path $PSScriptRoot -Parent
$pythonExe = Get-ProjectPython
$env:PYTHONPATH = Join-Path $repoRoot 'src'
Push-Location $repoRoot
try { & $pythonExe eval/run_eval.py; exit $LASTEXITCODE }
finally { Pop-Location }
