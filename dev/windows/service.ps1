# Manage the build server installed by install-service.ps1. The Windows
# counterpart of the Mac's dev/service.sh.
#
#   powershell -ExecutionPolicy Bypass -File dev\windows\service.ps1 start|stop|restart|status|logs
#
# stop: until the next start, logon or reboot. Running builds carry on where
# Windows lets them leave the task (see "Builds survive server restarts" in
# the README); restart, and Settings > Restart in the UI, never touch them.
param(
    [Parameter(Position = 0)]
    [ValidateSet("start", "stop", "restart", "status", "logs")]
    [string]$Command = "status"
)
. (Join-Path $PSScriptRoot "common.ps1")

$task = Get-UbsTask
$port = Get-UbsPort
if (-not $task -and $Command -ne "logs") {
    Write-Host "The '$UbsTaskName' task isn't installed. Run dev\windows\install-service.ps1 (or start.ps1 to run it in a window)."
    exit 1
}

switch ($Command) {
    "start" {
        Start-ScheduledTask -TaskName $UbsTaskName -ErrorAction Stop
        if (Wait-UbsHttp $port 30) { Write-Host "Started; answering on :$port." }
        else { Write-Host "Started the task, but :$port isn't answering yet. See: service.ps1 logs" }
    }
    "stop" {
        Stop-ScheduledTask -TaskName $UbsTaskName -ErrorAction SilentlyContinue
        Stop-UbsServerProcess
        Write-Host "Stopped. It starts again at the next logon / reboot, or with: service.ps1 start"
    }
    "restart" {
        # The whole task, so a changed supervisor (after an upgrade) is picked up too.
        Stop-ScheduledTask -TaskName $UbsTaskName -ErrorAction SilentlyContinue
        Stop-UbsServerProcess
        Start-ScheduledTask -TaskName $UbsTaskName -ErrorAction Stop
        if (Wait-UbsHttp $port 30) { Write-Host "Restarted; answering on :$port." }
        else { Write-Host "Restarted the task, but :$port isn't answering yet. See: service.ps1 logs" }
    }
    "status" {
        $info = Get-ScheduledTaskInfo -TaskName $UbsTaskName -ErrorAction SilentlyContinue
        Write-Host "Task '$UbsTaskName': $($task.State)"
        if ($info) {
            Write-Host "  last run:    $($info.LastRunTime)   (result $($info.LastTaskResult))"
        }
        Write-Host "  runs:        $($task.Actions[0].Execute) $($task.Actions[0].Arguments)"
        $sup = Get-UbsPid $UbsSupervisorPidFile
        $srv = Get-UbsPid $UbsServerPidFile
        if (Test-UbsPid $sup) { Write-Host "  supervisor:  pid $sup" } else { Write-Host "  supervisor:  not running" }
        if (Test-UbsPid $srv) { Write-Host "  server:      pid $srv" } else { Write-Host "  server:      not running" }
        if (Test-UbsHttp $port) { Write-Host "  http:        responding on :$port" }
        else { Write-Host "  http:        NOT responding on :$port" }
    }
    "logs" {
        if (-not (Test-Path $UbsLog)) { Write-Host "No log yet at $UbsLog"; exit 0 }
        Write-Host "Following $UbsLog (Ctrl-C to stop; the server keeps running)."
        Get-Content -Path $UbsLog -Tail 60 -Wait
    }
}
