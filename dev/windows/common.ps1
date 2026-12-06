# Shared by the dev\windows scripts (dot-sourced; not run on its own).
# Windows PowerShell 5.1 compatible: no ternaries, no ?? and no && / ||.

# "Continue", not "Stop": Windows PowerShell 5.1 turns anything a native
# program (pip, git, python) writes to stderr into a terminating error under
# "Stop". The scripts check $LASTEXITCODE and use -ErrorAction Stop on the
# cmdlets that must succeed instead.
$ErrorActionPreference = "Continue"

$UbsRoot     = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$UbsDev      = Join-Path $UbsRoot "dev"
$UbsVenv     = Join-Path $UbsRoot ".venv"
$UbsPython   = Join-Path $UbsVenv "Scripts\python.exe"
$UbsPythonW  = Join-Path $UbsVenv "Scripts\pythonw.exe"
$UbsSupervisor = Join-Path $UbsRoot "app\winservice.py"
$UbsLog      = Join-Path $UbsDev "server.log"
$UbsServerPidFile = Join-Path $UbsDev "server.pid"
$UbsSupervisorPidFile = Join-Path $UbsDev "supervisor.pid"
$UbsTaskName = "UnityBuildServer"
$UbsDefaultPort = 8712

function Get-UbsPid([string]$File) {
    if (-not (Test-Path $File)) { return 0 }
    $t = (Get-Content $File -Raw -ErrorAction SilentlyContinue)
    if (-not $t) { return 0 }
    $n = 0
    if ([int]::TryParse($t.Trim(), [ref]$n)) { return $n }
    return 0
}

# Is that pid a running Python (ours)? A stale pid file can name a pid that
# Windows has since given to something else.
function Test-UbsPid([int]$ProcessId) {
    if ($ProcessId -le 0) { return $false }
    $p = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if (-not $p) { return $false }
    return ($p.ProcessName -like "python*")
}

function Test-UbsHttp([int]$Port) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 -Uri "http://127.0.0.1:$Port/status"
        return ($r.StatusCode -eq 200)
    } catch {
        return $false
    }
}

function Wait-UbsHttp([int]$Port, [int]$Seconds) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-UbsHttp $Port) { return $true }
        Start-Sleep -Seconds 1
    }
    return $false
}

function Assert-UbsVenv {
    if (-not (Test-Path $UbsPython)) {
        throw "No virtualenv at $UbsVenv. Run dev\windows\setup.ps1 first."
    }
}

function Get-UbsTask {
    return Get-ScheduledTask -TaskName $UbsTaskName -ErrorAction SilentlyContinue
}

# Port the installed task was set up with (its --port argument), else the default.
function Get-UbsPort {
    $t = Get-UbsTask
    if ($t) {
        $m = [regex]::Match([string]$t.Actions[0].Arguments, "--port\s+(\d+)")
        if ($m.Success) { return [int]$m.Groups[1].Value }
    }
    if ($env:PORT) { return [int]$env:PORT }
    return $UbsDefaultPort
}

# The server follows its supervisor out within ~2 s (app\winservice.py); this
# waits for that, then makes sure.
function Stop-UbsServerProcess {
    $srv = Get-UbsPid $UbsServerPidFile
    $deadline = (Get-Date).AddSeconds(10)
    while ((Test-UbsPid $srv) -and ((Get-Date) -lt $deadline)) { Start-Sleep -Milliseconds 500 }
    if (Test-UbsPid $srv) { Stop-Process -Id $srv -Force -ErrorAction SilentlyContinue }
    $sup = Get-UbsPid $UbsSupervisorPidFile
    if (Test-UbsPid $sup) { Stop-Process -Id $sup -Force -ErrorAction SilentlyContinue }
}
