. (Join-Path $PSScriptRoot 'python.ps1')
$repoRoot = Split-Path $PSScriptRoot -Parent
$pythonExe = Get-ProjectPython
$env:PYTHONPATH = Join-Path $repoRoot 'src'
Push-Location $repoRoot
try {
    & $pythonExe -m compileall -q src eval
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $pythonExe eval/run_eval.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $pythonExe eval/smoke.py
    exit $LASTEXITCODE
} finally { Pop-Location }
