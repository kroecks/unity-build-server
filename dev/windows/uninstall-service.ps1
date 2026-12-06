# Stop the build server and remove its scheduled task (install-service.ps1).
# Leaves the venv, config, projects, logs and build output alone.
#
#   powershell -ExecutionPolicy Bypass -File dev\windows\uninstall-service.ps1
. (Join-Path $PSScriptRoot "common.ps1")

if (-not (Get-UbsTask)) {
    Write-Host "The '$UbsTaskName' task isn't installed; nothing to remove."
    exit 0
}
Stop-ScheduledTask -TaskName $UbsTaskName -ErrorAction SilentlyContinue
Stop-UbsServerProcess
Unregister-ScheduledTask -TaskName $UbsTaskName -Confirm:$false -ErrorAction Stop
Write-Host "Removed the '$UbsTaskName' task. Start it by hand with dev\windows\start.ps1, or reinstall with install-service.ps1."
