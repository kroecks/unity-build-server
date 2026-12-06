# Upgrade a git clone of the build server in place: pull, update the venv's
# packages, restart. The Windows counterpart of the Mac's `dev/upgrade.sh --git`.
# config\config.json, config\projects.json and the rest of config\ are
# git-ignored, so a pull never touches them.
#
#   powershell -ExecutionPolicy Bypass -File dev\windows\upgrade.ps1
#
# A running build keeps running: it runs under its own runner, from a
# snapshot of scripts\, and the restarted server picks it up again.
. (Join-Path $PSScriptRoot "common.ps1")
Assert-UbsVenv

Write-Host "== Unity build server upgrade ==" -ForegroundColor Cyan
Push-Location $UbsRoot
try {
    $dirty = git status --porcelain --untracked-files=no
    if ($dirty) {
        throw "There are local changes to tracked files; commit or stash them first:`n$($dirty -join "`n")"
    }
    $before = (git rev-parse --short HEAD).Trim()
    git pull --ff-only
    if ($LASTEXITCODE -ne 0) { throw "git pull --ff-only failed (see above)." }
    $after = (git rev-parse --short HEAD).Trim()
    Write-Host "Code: $before -> $after"
} finally {
    Pop-Location
}

& $UbsPython -m pip install --disable-pip-version-check -q -r (Join-Path $UbsRoot "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install failed (see above)." }

if (Get-UbsTask) {
    & (Join-Path $PSScriptRoot "service.ps1") restart
} else {
    Write-Host "The scheduled task isn't installed; restart start.ps1 yourself to run the new code."
}
