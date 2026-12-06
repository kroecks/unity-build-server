# Run the build server in this window (Ctrl-C stops it), under the same
# supervisor the scheduled task uses, so Settings > Restart works here too.
# For running it unattended, use install-service.ps1 instead.
#
#   powershell -ExecutionPolicy Bypass -File dev\windows\start.ps1
#   powershell -ExecutionPolicy Bypass -File dev\windows\start.ps1 -Port 9000 -HostAddress 127.0.0.1
#
# The server's own output goes to dev\server.log (follow it with service.ps1 logs).
param(
    [int]$Port = 8712,
    [string]$HostAddress = "0.0.0.0",
    [string]$Config = ""
)
. (Join-Path $PSScriptRoot "common.ps1")
Assert-UbsVenv

if (Get-UbsTask) {
    $state = (Get-UbsTask).State
    if ($state -eq "Running") {
        throw "The scheduled task '$UbsTaskName' is already running the server. Use dev\windows\service.ps1 stop first."
    }
}

$supArgs = @("-X", "utf8", $UbsSupervisor, "--host", $HostAddress, "--port", "$Port")
if ($Config) { $supArgs += @("--config", $Config) }
Write-Host "Starting the build server on ${HostAddress}:$Port (Ctrl-C to stop). Log: $UbsLog"
Write-Host "Open http://<this-pc>:$Port/"
& $UbsPython @supArgs
