# Regenerates the committed speech fixtures with the offline Windows SAPI voices
# (Microsoft Paulina pl-PL, Microsoft Zira en-US). No network, no real people: every name and
# number in speech.json is fictitious (44051401359 is a widely published test PESEL).
# Output: audio/*.wav (16 kHz mono PCM) and audio/transcripts.json.
# The sentences live in UTF-8 JSON because Windows PowerShell 5.1 reads scripts as ANSI.
# Usage: powershell -ExecutionPolicy Bypass -File engine/tests/fixtures/make_speech.ps1
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$out = Join-Path $PSScriptRoot 'audio'
New-Item -ItemType Directory -Force $out | Out-Null
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$items = Get-Content -Raw -Encoding UTF8 (Join-Path $PSScriptRoot 'speech.json') | ConvertFrom-Json
foreach ($item in $items) {
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $synth.SelectVoice($item.voice)
    $synth.SetOutputToWaveFile((Join-Path $out $item.file), $format)
    $synth.Speak($item.text)
    $synth.Dispose()
}
$json = $items | Select-Object file, lang, text, pii | ConvertTo-Json -Depth 4
[System.IO.File]::WriteAllText((Join-Path $out 'transcripts.json'), $json, (New-Object System.Text.UTF8Encoding $false))
Get-ChildItem $out | Select-Object Name, Length
