# Run the build server automatically on this Windows machine: the Windows
# counterpart of the Mac's dev/install-service.sh (a LaunchAgent).
#
#   powershell -ExecutionPolicy Bypass -File dev\windows\install-service.ps1
#   powershell -ExecutionPolicy Bypass -File dev\windows\install-service.ps1 -Port 9000
#   powershell -ExecutionPolicy Bypass -File dev\windows\install-service.ps1 -AtStartup   # (Administrator)
#
# It registers a Task Scheduler task, "UnityBuildServer", that runs the
# supervisor (app\winservice.py) as YOU. The supervisor keeps the server
# running and restarts it if it crashes, like launchd's KeepAlive.
#
# Why a task running as you, not a Windows service running as LocalSystem:
# builds need your Unity license and Hub sign-in, your git credentials (Git
# Credential Manager) and your user's editor installs. A LocalSystem service
# has none of those. Same reason the Mac uses a LaunchAgent, not a daemon.
#
# Default trigger: when you log on (like the LaunchAgent). Turn on automatic
# logon so a reboot brings it back unattended (see the notes at the end).
# -AtStartup instead starts it at boot without anyone logging on; it asks for
# your Windows password (Task Scheduler stores it to run the task as you) and
# needs an Administrator PowerShell.
param(
    [int]$Port = 8712,
    [string]$HostAddress = "0.0.0.0",
    [string]$Config = "",
    [switch]$AtStartup
)
. (Join-Path $PSScriptRoot "common.ps1")
Assert-UbsVenv
if (-not (Test-Path $UbsPythonW)) { throw "No pythonw.exe in $UbsVenv\Scripts (re-run setup.ps1)." }

Write-Host "== Installing the '$UbsTaskName' scheduled task ==" -ForegroundColor Cyan

# 1. A server started by hand (start.ps1) would hold the port.
if (Test-UbsHttp $Port) {
    $old = Get-UbsTask
    if ($old) {
        Write-Host "Stopping the currently installed task first ..."
        Stop-ScheduledTask -TaskName $UbsTaskName -ErrorAction SilentlyContinue
        Stop-UbsServerProcess
    } else {
        throw "Something is already answering on port $Port (a server started with start.ps1?). Stop it, then run this again."
    }
}

# 2. The task.
$user = "$env:USERDOMAIN\$env:USERNAME"
$argList = "-X utf8 `"$UbsSupervisor`" --host $HostAddress --port $Port"
if ($Config) { $argList += " --config `"$((Resolve-Path $Config).Path)`"" }
$action = New-ScheduledTaskAction -Execute $UbsPythonW -Argument $argList -WorkingDirectory $UbsRoot
# No time limit (the default stops a task after 3 days), restart the
# supervisor itself if it ever dies, never a second copy.
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -MultipleInstances IgnoreNew
$desc = "Unity build server ($UbsRoot), port $Port. Installed by dev\windows\install-service.ps1."

if ($AtStartup) {
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $cred = Get-Credential -UserName $user -Message "Your Windows password, so the build server can run as you at startup"
    if (-not $cred) { throw "No password given." }
    $task = Register-ScheduledTask -TaskName $UbsTaskName -Action $action -Trigger $trigger `
        -Settings $settings -Description $desc -User $user `
        -Password $cred.GetNetworkCredential().Password -RunLevel Limited -Force -ErrorAction Stop
} else {
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    $task = Register-ScheduledTask -TaskName $UbsTaskName -Action $action -Trigger $trigger `
        -Principal $principal -Settings $settings -Description $desc -Force -ErrorAction Stop
}
Write-Host "Registered: $UbsPythonW $argList"

# 3. Start it now and check it answers.
Start-ScheduledTask -TaskName $UbsTaskName -ErrorAction Stop
if (Wait-UbsHttp $Port 30) {
    Write-Host "OK: the server is up on :$Port and kept running by Task Scheduler." -ForegroundColor Green
} else {
    Write-Host "Installed, but /status didn't answer within 30 s. Check: dev\windows\service.ps1 logs" -ForegroundColor Yellow
}

$when = "when $user logs on"
if ($AtStartup) { $when = "when Windows starts" }
Write-Host @"

------------------------------------------------------------------------
Done. The server now starts $when and restarts if it crashes.

To come back by itself after a reboot (logon trigger), let Windows log in
automatically. Sysinternals Autologon is the simplest way:
  https://learn.microsoft.com/sysinternals/downloads/autologon

Keep the PC from sleeping (an Administrator prompt):
  powercfg /change standby-timeout-ac 0

Manage it with:  powershell -ExecutionPolicy Bypass -File dev\windows\service.ps1 {start|stop|restart|status|logs}
Remove it with:  powershell -ExecutionPolicy Bypass -File dev\windows\uninstall-service.ps1
------------------------------------------------------------------------
"@
