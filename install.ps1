# Discord Profile Presets installer for Windows.
#
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/dan1M/discord-profile-presets/main/install.ps1 | iex"
#
# Installs uv (https://docs.astral.sh/uv/) if needed, then installs the
# `discord-presets` command with it. uv also fetches Python if you don't have it.
# Re-run it to update.

$ErrorActionPreference = "Stop"

$Repo = "dan1M/discord-profile-presets"
$Source = if ($env:DPP_SOURCE) { $env:DPP_SOURCE } else {
    "discord-profile-presets @ https://github.com/$Repo/archive/refs/heads/main.zip"
}

function Say($msg) { Write-Host "  $msg" }

function Find-Uv {
    $cmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($p in @("$env:USERPROFILE\.local\bin\uv.exe", "$env:USERPROFILE\.cargo\bin\uv.exe")) {
        if (Test-Path $p) { return $p }
    }
    return $null
}

Say "Installing Discord Profile Presets..."

$uv = Find-Uv
if (-not $uv) {
    Say "uv not found, installing it first..."
    powershell -NoProfile -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $uv = Find-Uv
}
if (-not $uv) {
    Say "Couldn't find uv after installing it. Open a new terminal and run this again."
    exit 1
}

& $uv tool install --force --quiet $Source
if ($LASTEXITCODE -ne 0) { Say "Installation failed (see the error above)."; exit 1 }
& $uv tool update-shell *> $null

Say ""
Say "Done! Open a new terminal and run:  discord-presets"
Say "Your presets will be stored in:     $env:USERPROFILE\discord-presets"
Say "To update, run the install command again."
Say "To uninstall:  uv tool uninstall discord-profile-presets"
