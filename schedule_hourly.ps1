# Registers (or replaces) the Windows scheduled task that saves an hourly report for the website.
# It only runs while the computer is on; if a run was missed, it runs once when the PC is back.
# Remove: Unregister-ScheduledTask -TaskName SolanaMemecoinAgent -Confirm:$false

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$here\run_hourly.ps1`"" `
    -WorkingDirectory $here
$start = (Get-Date).Date.AddHours((Get-Date).Hour + 1)   # top of the next hour
$trigger = New-ScheduledTaskTrigger -Once -At $start -RepetitionInterval (New-TimeSpan -Hours 1)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 20) -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask -TaskName "SolanaMemecoinAgent" -Action $action -Trigger $trigger `
    -Settings $settings -Description "Hourly Solana memecoin report for the website" -Force | Out-Null
Write-Host "Scheduled hourly from $($start.ToString('HH:mm')). Log: $here\logs\agent.log"
