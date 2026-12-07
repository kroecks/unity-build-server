# One-time setup of the build server on a Windows build machine: checks the
# tools a Windows build needs, creates .venv and installs the server's
# Python packages. Safe to run again (e.g. after an upgrade).
#
#   powershell -ExecutionPolicy Bypass -File dev\windows\setup.ps1
#   powershell -ExecutionPolicy Bypass -File dev\windows\setup.ps1 -Port 9000
#
# Then: dev\windows\start.ps1 to try it in this window, or
#       dev\windows\install-service.ps1 to run it at logon, like the Mac's LaunchAgent.
param(
    [int]$Port = 8712
)
. (Join-Path $PSScriptRoot "common.ps1")

Write-Host "== Unity build server: Windows setup ==" -ForegroundColor Cyan
Write-Host "Server folder: $UbsRoot"
$problems = @()

# 1. Python 3.10+ (python.org installer; the "py" launcher comes with it).
$basePy = $null
foreach ($cand in @(@("py", "-3"), @("python"))) {
    $exe = $cand[0]
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
    $pyArgs = @()
    if ($cand.Count -gt 1) { $pyArgs = @($cand[1..($cand.Count - 1)]) }
    $ver = & $exe @pyArgs -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
    if ($LASTEXITCODE -eq 0 -and $ver) {
        $parts = $ver.Trim().Split(".")
        if ([int]$parts[0] -eq 3 -and [int]$parts[1] -ge 10) {
            $basePy = @($exe) + $pyArgs
            Write-Host "Python $($ver.Trim()): $exe $($pyArgs -join ' ')"
            break
        }
    }
}
if (-not $basePy) {
    throw ("Python 3.10 or newer wasn't found. Install it from https://www.python.org/downloads/windows/ " +
           "(tick 'Add python.exe to PATH'; the Microsoft Store stub doesn't count), then run this again.")
}

# 2. The virtualenv + packages.
if (-not (Test-Path $UbsPython)) {
    Write-Host "Creating $UbsVenv ..."
    $pyExe = $basePy[0]
    $pyRest = @()
    if ($basePy.Count -gt 1) { $pyRest = @($basePy[1..($basePy.Count - 1)]) }
    & $pyExe @pyRest -m venv $UbsVenv
    if ($LASTEXITCODE -ne 0) { throw "python -m venv failed." }
}
Write-Host "Installing requirements.txt into the venv ..."
& $UbsPython -m pip install --disable-pip-version-check -q --upgrade pip
& $UbsPython -m pip install --disable-pip-version-check -q -r (Join-Path $UbsRoot "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install failed (see above)." }
& $UbsPython -c "import fastapi, uvicorn, psutil"
if ($LASTEXITCODE -ne 0) { throw "The venv can't import fastapi / uvicorn / psutil." }

# 3. Tools builds need. Missing ones are reported, not fatal: the server
#    starts without them and each build says what it's missing too.
if (Get-Command git -ErrorAction SilentlyContinue) {
    Write-Host "git: $((git --version) -join ' ')"
} else {
    $problems += "git isn't on PATH. Install Git for Windows (https://git-scm.com/download/win); the default options are fine."
}

$hub = Join-Path $env:ProgramFiles "Unity Hub\Unity Hub.exe"
if (Test-Path $hub) {
    Write-Host "Unity Hub: $hub"
} else {
    $problems += "Unity Hub isn't installed in its default place ($hub). Install it, sign in once and activate a license. Builds install the editor version a project needs (with the Windows IL2CPP module) through the Hub."
}

$vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
$msvc = $null
if (Test-Path $vswhere) {
    $msvc = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>$null
}
if ($msvc) {
    Write-Host "Visual Studio C++ tools: $msvc"
} else {
    $problems += "Visual Studio's C++ tools weren't found. Windows IL2CPP builds need Visual Studio 2022 (Community is fine) or its Build Tools with the 'Desktop development with C++' workload."
}

# Optional: ffmpeg records Windows clients started from the Launch tab.
$ffmpeg = Get-Command ffmpeg -ErrorAction SilentlyContinue
if ($ffmpeg) {
    Write-Host "ffmpeg (records Windows clients): $($ffmpeg.Source)"
} else {
    Write-Host "ffmpeg not found (optional): recording Windows clients needs it -- winget install Gyan.FFmpeg" -ForegroundColor DarkYellow
}

# 4. Firewall: let phones / the Mac / your browser reach the port.
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
$ruleName = "Unity build server (TCP $Port)"
$rule = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
if ($rule) {
    Write-Host "Firewall: '$ruleName' already allows the port."
} elseif ($isAdmin) {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol TCP -LocalPort $Port `
        -Action Allow -Profile Private,Domain | Out-Null
    Write-Host "Firewall: added '$ruleName' (private and domain networks)."
} else {
    $problems += ("The firewall will block other machines from port $Port. From an Administrator PowerShell, run:`n" +
        "      New-NetFirewallRule -DisplayName '$ruleName' -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow -Profile Private,Domain")
}

# 4b. Firewall for finding the other build machines on the network (mDNS,
#     UDP 5353). Without it, pairing still works by typing the address.
$mdnsRule = "Unity build server (mDNS)"
if (Get-NetFirewallRule -DisplayName $mdnsRule -ErrorAction SilentlyContinue) {
    Write-Host "Firewall: '$mdnsRule' already allows discovery."
} elseif ($isAdmin) {
    New-NetFirewallRule -DisplayName $mdnsRule -Direction Inbound -Protocol UDP -LocalPort 5353 `
        -Action Allow -Profile Private,Domain | Out-Null
    Write-Host "Firewall: added '$mdnsRule' so the Mac can find this PC."
} else {
    $problems += ("The firewall may stop the other build machines from finding this one (they can still be added by address). From an Administrator PowerShell, run:`n" +
        "      New-NetFirewallRule -DisplayName '$mdnsRule' -Direction Inbound -Protocol UDP -LocalPort 5353 -Action Allow -Profile Private,Domain")
}

# 5. Config. No config.json is fine: the server starts with defaults and
#    Settings in the UI writes it.
$cfg = Join-Path $UbsRoot "config\config.json"
if (-not (Test-Path $cfg)) {
    Write-Host "No config\config.json yet: the server starts with defaults; set a build token under Settings."
}

Write-Host ""
if ($problems.Count) {
    Write-Host "Set up, with things to fix before Windows builds will work:" -ForegroundColor Yellow
    foreach ($p in $problems) { Write-Host "  - $p" -ForegroundColor Yellow }
} else {
    Write-Host "Set up. Everything a Windows build needs was found." -ForegroundColor Green
}
Write-Host ""
Write-Host "Next:"
Write-Host "  Try it in this window:      powershell -ExecutionPolicy Bypass -File dev\windows\start.ps1"
Write-Host "  Run it at every logon:      powershell -ExecutionPolicy Bypass -File dev\windows\install-service.ps1"
