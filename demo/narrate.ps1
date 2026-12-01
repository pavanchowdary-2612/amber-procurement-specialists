param([Parameter(Mandatory=$true)][string]$InputJson, [Parameter(Mandatory=$true)][string]$OutputDir)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$lines = Get-Content -LiteralPath $InputJson -Raw | ConvertFrom-Json
$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer
$speaker.Rate = 0
$speaker.Volume = 100
for ($i = 0; $i -lt $lines.Count; $i++) {
    $path = Join-Path $OutputDir ('voice-{0:D2}.wav' -f ($i + 1))
    $speaker.SetOutputToWaveFile($path)
    $speaker.Speak([string]$lines[$i])
    $speaker.SetOutputToNull()
}
$speaker.Dispose()
