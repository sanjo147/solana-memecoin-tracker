# Registers (or replaces) a Windows task that starts the website when you sign in,
# so http://localhost:8765 is always up while the PC is on. Starts it right away too.
# Remove: Unregister-ScheduledTask -TaskName SolanaMemecoinWebsite -Confirm:$false
# Phone on the same Wi-Fi: change the argument below to "website.py serve --lan" and run this again
# (Windows will ask once whether to allow Python through the firewall).

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$action = New-ScheduledTaskAction -Execute "$here\.venv\Scripts\pythonw.exe" `
    -Argument "`"$here\website.py`" serve" -WorkingDirectory $here
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName "SolanaMemecoinWebsite" -Action $action -Trigger $trigger `
    -Settings $settings -Description "Website for the Solana memecoin agent (http://localhost:8765)" -Force | Out-Null
Start-ScheduledTask -TaskName "SolanaMemecoinWebsite"
Write-Host "Website task registered. Open http://localhost:8765"
