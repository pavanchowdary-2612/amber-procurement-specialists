function Get-ProjectPython {
    $command = Get-Command python.exe -ErrorAction SilentlyContinue | Where-Object { $_.Source -notmatch '\\WindowsApps\\' } | Select-Object -First 1
    if ($command) { return $command.Source }
    $localPrograms = Join-Path $env:USERPROFILE 'AppData\Local\Programs\Python'
    $candidate = Get-ChildItem -Path (Join-Path $localPrograms 'Python*\python.exe') -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
    if ($candidate) { return $candidate.FullName }
    throw 'Python 3.10+ was not found. Install Python and add it to PATH, then rerun this script.'
}
