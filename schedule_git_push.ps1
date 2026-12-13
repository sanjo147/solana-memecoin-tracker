# Registers (or replaces) the Windows task that pushes code changes to GitHub once a day.
# Runs at 23:30; if the PC was off then, it runs once as soon as the PC is back on.
# Remove: Unregister-ScheduledTask -TaskName SolanaMemecoinGitPush -Confirm:$false

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$here\push_daily.ps1`"" `
    -WorkingDirectory $here
$trigger = New-ScheduledTaskTrigger -Daily -At "23:30"
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName "SolanaMemecoinGitPush" -Action $action -Trigger $trigger `
    -Settings $settings -Description "Daily push of the memecoin tracker's code to GitHub" -Force | Out-Null
Write-Host "Daily GitHub push scheduled for 23:30. Log: $here\logs\git_push.log"
