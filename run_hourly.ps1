# Runs the free (no-AI) update once and saves the market report for the website.
# Called by the Windows scheduled task every hour; you can also run it by hand.
$ErrorActionPreference = "Continue"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here
New-Item -ItemType Directory -Force "$here\logs" | Out-Null
$log = "$here\logs\agent.log"
$env:PYTHONIOENCODING = "utf-8"
"==== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ====" | Out-File -Append -Encoding utf8 $log
& "$here\.venv\Scripts\python.exe" "$here\agent.py" --free *>&1 | Out-File -Append -Encoding utf8 $log
$code = $LASTEXITCODE
# Keep the log small: last 1000 lines only.
$lines = Get-Content $log -Tail 1000
$lines | Set-Content -Encoding utf8 $log
exit $code
