# setup.ps1 — one-time download of everything the pipeline needs.
# Run it yourself in a normal PowerShell window (right-click > Run with PowerShell,
# or: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1).
#
# Nothing is installed system-wide: binaries land in tools\, models in models\,
# the Python env in %LOCALAPPDATA%\dsh-media\venv.
param(
  [switch]$CheckOnly,
  [switch]$NoPython,
  [switch]$AllVoices,
  [switch]$Force
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest is slow with the bar on
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$tools = Join-Path $root 'tools'
$models = Join-Path $root 'models'
New-Item -ItemType Directory -Force -Path $tools, $models, (Join-Path $root 'work') | Out-Null

$ProjectKind = if ((Split-Path -Leaf $root) -eq 'dubbing') { 'dubbing' } else { 'shorts' }
Write-Host "== setup: $ProjectKind ==" -ForegroundColor Cyan

function Get-File($url, $dest, $minBytes, $label) {
  if ((Test-Path $dest) -and -not $Force) {
    $size = (Get-Item $dest).Length
    if ($size -ge $minBytes) { Write-Host ("  ok    {0} already present ({1:N1} MB)" -f $label, ($size/1MB)) -ForegroundColor Green; return }
    Write-Host ("  redo  {0} (incomplete: {1:N1} MB)" -f $label, ($size/1MB)) -ForegroundColor Yellow
  }
  Write-Host ("  get   {0}" -f $label) -ForegroundColor Yellow
  $part = "$dest.part"
  try {
    Invoke-WebRequest -Uri $url -OutFile $part -UseBasicParsing -TimeoutSec 0 -Headers @{ 'User-Agent' = 'Mozilla/5.0 dsh-setup' }
    Move-Item $part $dest -Force
    Write-Host ("  ok    {0} ({1:N1} MB)" -f $label, ((Get-Item $dest).Length/1MB)) -ForegroundColor Green
  } catch {
    if (Test-Path $part) { Remove-Item $part -Force -ErrorAction SilentlyContinue }
    Write-Host ("  FAIL  {0}: {1}" -f $label, $_.Exception.Message) -ForegroundColor Red
  }
}

function Test-Have($path) { Test-Path $path }

# --- checks -----------------------------------------------------------------
$ytdlpPath = Join-Path $tools 'yt-dlp.exe'
$whisperPath = Join-Path $models 'ggml-small.bin'
$piperPath = Join-Path $models 'fa_IR-amir-medium.onnx'

if ($CheckOnly) {
  Write-Host "`n-- status --" -ForegroundColor Cyan
  if (Get-Command ffmpeg -ErrorAction SilentlyContinue) { Write-Host '  ok    ffmpeg' -ForegroundColor Green } else { Write-Host '  MISS  ffmpeg' -ForegroundColor Red }
  if (Test-Have $ytdlpPath) { Write-Host '  ok    yt-dlp' -ForegroundColor Green } elseif ($ProjectKind -eq 'shorts') { Write-Host '  MISS  tools\yt-dlp.exe' -ForegroundColor Yellow }
  if (Test-Have $whisperPath) { Write-Host '  ok    whisper ggml-small' -ForegroundColor Green } else { Write-Host '  MISS  models\ggml-small.bin' -ForegroundColor Yellow }
  if (Test-Have $piperPath) { Write-Host '  ok    Persian voice (Piper)' -ForegroundColor Green } elseif ($ProjectKind -eq 'dubbing') { Write-Host '  MISS  models\fa_IR-amir-medium.onnx' -ForegroundColor Yellow }
  return
}

# --- downloads ---------------------------------------------------------------
Write-Host "`n-- downloads --" -ForegroundColor Cyan

if ($ProjectKind -eq 'shorts') {
  Get-File 'https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe' $ytdlpPath 5MB 'yt-dlp.exe (video downloader)'
}

Get-File 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin' `
         (Join-Path $models 'ggml-small.bin') 200MB 'whisper ggml-small.bin (~466 MB)'
# NOTE: no VAD model here. The silero ggml file is not published in
# ggerganov/whisper.cpp (that path returns 404), and the pipeline does not need it:
# it only improves segment splitting inside the whisper filter, which we do not pass.

if ($ProjectKind -eq 'dubbing') {
  $piperBase = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/fa/fa_IR/amir/medium/'
  Get-File ($piperBase + 'fa_IR-amir-medium.onnx?download=true') $piperPath 30MB 'Persian voice fa_IR-amir-medium.onnx (~61 MB)'
  Get-File ($piperBase + 'fa_IR-amir-medium.onnx.json?download=true') (Join-Path $models 'fa_IR-amir-medium.onnx.json') 0.5KB 'Persian voice config'

  # Every other Persian voice in rhasspy/piper-voices. Voices differ a lot in how
  # natural they sound, so compare them on a real line before committing.
  $otherVoices = @{
    'ganji'        = 'ganji/medium/fa_IR-ganji-medium'
    'gyro'         = 'gyro/medium/fa_IR-gyro-medium'
    'reza_ibrahim' = 'reza_ibrahim/medium/fa_IR-reza_ibrahim-medium'
    'magnoliasis'  = 'magnoliasis/medium/fa_IR-magnoliasis-medium'
    'ganji_adabi'  = 'ganji_adabi/medium/fa_IR-ganji_adabi-medium'
  }
  $voiceBase = 'https://huggingface.co/rhasspy/piper-voices/resolve/main/fa/fa_IR/'
  $names = if ($AllVoices) { $otherVoices.Keys } else { @() }
  foreach ($v in $names) {
    $stem = "fa_IR-$v-medium"
    Get-File ($voiceBase + $otherVoices[$v] + '.onnx?download=true') (Join-Path $models "$stem.onnx") 20MB "Persian voice $v"
    Get-File ($voiceBase + $otherVoices[$v] + '.onnx.json?download=true') (Join-Path $models "$stem.onnx.json") 0.5KB "Persian voice $v config"
  }
  if (-not $AllVoices) {
    Write-Host "  note  other Persian voices (ganji, gyro, reza_ibrahim, magnoliasis, ganji_adabi)" -ForegroundColor Yellow
    Write-Host "        not fetched. Re-run with -AllVoices to compare them before choosing a voice." -ForegroundColor Yellow
  }
}

# --- python env --------------------------------------------------------------
if (-not $NoPython -and $ProjectKind -eq 'dubbing') {
  Write-Host "`n-- python env for Piper TTS --" -ForegroundColor Cyan
  $venv = Join-Path $env:LOCALAPPDATA 'dsh-media\venv'
  $py = Join-Path $venv 'Scripts\python.exe'
  $basePythons = @(
    '~\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
  ) + (Get-Command python, python3 -ErrorAction SilentlyContinue | ForEach-Object { $_.Source })
  $base = $basePythons | Where-Object { Test-Path $_ } | Select-Object -First 1
  if (-not $base) {
    Write-Host '  FAIL  no Python found. Install Python 3.10-3.12 from python.org, then re-run.' -ForegroundColor Red
  } else {
    if (-not (Test-Path $py)) {
      Write-Host '  create venv…' -ForegroundColor Yellow
      & $base -m venv $venv
    }
    & $py -m pip install --upgrade pip --quiet
    Write-Host '  install piper-tts + onnxruntime + edge-tts…' -ForegroundColor Yellow
    & $py -m pip install --quiet 'piper-tts' 'onnxruntime' 'edge-tts'
    if ($LASTEXITCODE -eq 0) { Write-Host '  ok    piper-tts + edge-tts installed' -ForegroundColor Green }
    else { Write-Host '  FAIL  pip install failed (see output above)' -ForegroundColor Red }
    # speak a test line with the most natural voice so the choice is audible
    # (the text lives in voice_sample.py, never in this file: a Persian literal in a
    #  .ps1 read as ANSI arrives as mojibake and edge-tts rejects it)
    Write-Host '  making voice samples…' -ForegroundColor Yellow
    $sampler = Join-Path $root 'scripts\voice_sample.py'
    if (Test-Path $sampler) {
      & $py $sampler --engine edge
      if ($LASTEXITCODE -eq 0) { Write-Host '  ok    work\voice-samples\ — listen before you commit' -ForegroundColor Green }
      else { Write-Host '  note  voice samples failed (edge needs internet). Local Piper voices still work.' -ForegroundColor Yellow }
    }
  }
}

Write-Host "`nDone. Run scripts\smoke.ps1 to verify." -ForegroundColor Cyan
