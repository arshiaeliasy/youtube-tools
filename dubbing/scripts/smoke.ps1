# smoke.ps1 â€” verify this project's environment, run it from the project root:
#   powershell -ExecutionPolicy Bypass -File scripts\smoke.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $root
$py = '~\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }

function Step($n) { Write-Host "`n== $n ==" -ForegroundColor Cyan }
function Ok($m)   { Write-Host "  ok   $m" -ForegroundColor Green }
function Bad($m)  { Write-Host "  FAIL $m" -ForegroundColor Red }

Step 'tools'
foreach ($t in @('ffmpeg', 'ffprobe')) {
  if (Get-Command $t -ErrorAction SilentlyContinue) { Ok "$t on PATH" } else { Bad "$t missing" }
}
foreach ($f in @('models\ggml-small.bin', 'models\fa_IR-amir-medium.onnx')) {
  if (Test-Path $f) { Ok "$f ($([math]::Round((Get-Item $f).Length/1MB,0)) MB)" }
  else { Write-Host "  note $f not downloaded yet (run scripts\setup.ps1)" -ForegroundColor Yellow }
}
$venvPy = Join-Path $env:LOCALAPPDATA 'dsh-media\venv\Scripts\python.exe'
if (Test-Path $venvPy) { Ok "piper venv at $venvPy" } else { Write-Host "  note piper venv missing (run scripts\setup.ps1)" -ForegroundColor Yellow }

Step 'python syntax'
& $py -m py_compile scripts\common.py scripts\transcribe.py scripts\subs.py scripts\tts.py scripts\dub.py scripts\translate_only.py scripts\selftest.py
if ($LASTEXITCODE -eq 0) { Ok 'all modules compile' } else { Bad 'syntax error' }

Step 'caption engine'
& $py -c "import sys; sys.path.insert(0,'scripts'); import subs; print('  styles:', ', '.join(subs.PRESETS))"
if ($LASTEXITCODE -eq 0) { Ok 'subs.py loads' } else { Bad 'subs.py broken' }

Step 'voice backends'
& $py -c "import sys; sys.path.insert(0,'scripts'); import tts; print('  piper voices:', ', '.join(tts.PERSIAN_PIPER_VOICES)); print('  edge voices :', ', '.join(tts.EDGE_VOICES.values()))"
if ($LASTEXITCODE -eq 0) { Ok 'tts.py loads' } else { Bad 'tts.py broken' }
$venvPy = Join-Path $env:LOCALAPPDATA 'dsh-media\venv\Scripts\python.exe'
if (Test-Path $venvPy) {
  # one quiet probe: importing "piper" emits a deprecation warning on stderr, and with
  # $ErrorActionPreference='Stop' a native stderr line would abort this script.
  $probe = & $venvPy -c "import importlib.util as u; print('piper' if u.find_spec('piper_tts') or u.find_spec('piper') else 'no-piper'); print('edge' if u.find_spec('edge_tts') else 'no-edge')" 2>&1
  if ($probe -match 'piper') { Ok 'piper-tts installed' } else { Write-Host '  note piper-tts not installed yet' -ForegroundColor Yellow }
  if ($probe -match 'edge') { Ok 'edge-tts installed (natural voice available)' } else { Write-Host '  note edge-tts not installed yet' -ForegroundColor Yellow }
} else { Write-Host '  note piper/edge venv missing (run scripts\setup.ps1)' -ForegroundColor Yellow }

Step 'offline pipeline selftest'
& $py scripts\selftest.py
if ($LASTEXITCODE -ne 0) { Bad 'selftest failed' }

Step 'manifest check'
if (Test-Path 'translation.schema.json') { Ok 'translation.schema.json present' }
foreach ($doc in @('docs\step-by-step-fa.md', 'docs\subtitle-styles.md', 'docs\voice-options-fa.md')) {
  if (Test-Path $doc) { Ok "$doc present" } else { Bad "$doc missing" }
}

Write-Host "`nNext: read docs\step-by-step-fa.md, then:
  python scripts\dub.py input\your.mp4 --engine edge --voice farid --speed 1.08 --sub-style karaoke" -ForegroundColor Cyan
