# smoke test — run from the project root:  pwsh -File scripts/smoke.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $root
$py = '~\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }

function Step($name) { Write-Host "`n== $name ==" -ForegroundColor Cyan }
function Ok($msg)   { Write-Host "  ok   $msg" -ForegroundColor Green }
function Bad($msg)  { Write-Host "  FAIL $msg" -ForegroundColor Red }

Step 'tools'
foreach ($t in @('ffmpeg', 'ffprobe')) {
  if (Get-Command $t -ErrorAction SilentlyContinue) { Ok "$t on PATH" } else { Bad "$t missing" }
}
$model = Join-Path $root 'models\ggml-small.bin'
if (Test-Path $model) { Ok "whisper model $([math]::Round((Get-Item $model).Length/1MB,0)) MB" }
else { Write-Host "  note whisper model not downloaded yet (transcription will be skipped)" -ForegroundColor Yellow }
$ytdlp = Join-Path $root 'tools\yt-dlp.exe'
if (Test-Path $ytdlp) { Ok 'yt-dlp present' } else { Write-Host "  note yt-dlp not downloaded yet (download step will be skipped)" -ForegroundColor Yellow }

Step 'synthetic test media'
& $py 'scripts\make_test_clip.py' --out 'tests\media'

Step 'media probe'
& ffprobe -v error -select_streams v:0 -show_entries stream=width,height,duration -of csv=p=0 'tests\media\test-long.mp4'

Step 'manifest validation (dry run)'
& $py 'scripts\clips.py' 'tests\smoke-clips.json' --dry-run

Step 'render two clips'
& $py 'scripts\clips.py' 'tests\smoke-clips.json'

Step 'verify output'
Get-ChildItem 'output\smoke-*\*.mp4' -ErrorAction SilentlyContinue | ForEach-Object {
  $dims = & ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 $_.FullName
  Ok "$($_.Name)  $([math]::Round($_.Length/1KB,0)) KB  $dims"
}

Write-Host "`nDone. Open output\smoke-first-cut\smoke-first-cut.mp4 to eyeball it." -ForegroundColor Cyan