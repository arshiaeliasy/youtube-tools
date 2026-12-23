# make_voice_samples.ps1 — one MP3 per Persian voice, same sentence, so you can pick
# the voice by ear instead of by guesswork.
#
# The sentence lives in scripts\voice_sample.py, not here. A Persian literal inside a
# .ps1 file is read using the console codepage when Windows PowerShell parses it, so it
# arrives at edge-tts as mojibake ("Ø³Ù„Ø§Ù…") and synthesis fails. Keeping the text in a
# UTF-8 Python file avoids that entirely.
#
#   powershell -ExecutionPolicy Bypass -File scripts\make_voice_samples.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\make_voice_samples.ps1 -Engine piper
#   powershell -ExecutionPolicy Bypass -File scripts\make_voice_samples.ps1 -List
param(
  [ValidateSet('edge', 'piper', 'both')][string]$Engine = 'both',
  [string]$Voice = '',
  [string]$Text = '',
  [switch]$List
)
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $root

$py = Join-Path $env:LOCALAPPDATA 'dsh-media\venv\Scripts\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }
$sampler = Join-Path $root 'scripts\voice_sample.py'
if (-not (Test-Path $sampler)) { Write-Host "missing $sampler" -ForegroundColor Red; exit 1 }

$argv = @($sampler, '--engine', $Engine)
if ($Voice) { $argv += @('--voice', $Voice) }
if ($Text)  { $argv += @('--text', $Text) }
if ($List)  { $argv += '--list' }

& $py @argv
exit $LASTEXITCODE