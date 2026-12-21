# Discord Profile Presets installer for Windows.
#
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/dan1M/discord-profile-presets/main/install.ps1 | iex"
#
# Installs uv (https://docs.astral.sh/uv/) if needed, then installs the
# `discord-presets` command with it. uv also fetches Python if you don't have it.
# Re-run it to update.
# Also turns on Tab completion in your PowerShell profile (set DPP_NO_COMPLETION=1 to skip),
# and asks where to keep your presets (Enter = default; DPP_PRESETS_DIR=<folder> to
# set it without being asked).

$ErrorActionPreference = "Stop"

function Invoke-Quiet($block) {
    # Runs a program with its messages hidden. Windows PowerShell 5.1 turns anything
    # a program writes to stderr into an error once redirected, and "Stop" would
    # then abort the install over an info line like uv's "Updated PATH...".
    $saved = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & $block 2>$null } finally { $ErrorActionPreference = $saved }
}

$Repo = "dan1M/discord-profile-presets"
function Say($msg) { Write-Host "  $msg" }

function Get-LatestTag {
    # The latest release's tag, read from the redirect of /releases/latest (no API key,
    # no rate limit). $null if there's no release yet.
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        $req = [Net.HttpWebRequest]::Create("https://github.com/$Repo/releases/latest")
        $req.AllowAutoRedirect = $false
        $req.Method = "HEAD"
        $req.UserAgent = "discord-presets-installer"
        $resp = $req.GetResponse()
        $loc = $resp.Headers["Location"]
        $resp.Close()
        if ($loc -match '/releases/tag/(v\d+\.\d+\.\d+)$') { return $Matches[1] }
    } catch { }
    return $null
}

# Installs the latest release (a tested, published version), not whatever is on main.
if ($env:DPP_SOURCE) {
    $Source = $env:DPP_SOURCE
} else {
    $Tag = Get-LatestTag
    if ($Tag) {
        $Source = "discord-profile-presets @ https://github.com/$Repo/archive/refs/tags/$Tag.zip"
    } else {
        $Source = "discord-profile-presets @ https://github.com/$Repo/archive/refs/heads/main.zip"
    }
}

function Find-Uv {
    $cmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($p in @("$env:USERPROFILE\.local\bin\uv.exe", "$env:USERPROFILE\.cargo\bin\uv.exe")) {
        if (Test-Path $p) { return $p }
    }
    return $null
}

Say "Installing Discord Profile Presets $(if ($Tag) { $Tag } else { '(latest code)' })..."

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
Invoke-Quiet { & $uv tool update-shell } | Out-Null
$Exe = Join-Path (& $uv tool dir --bin | Select-Object -First 1) "discord-presets.exe"

# --- presets folder -------------------------------------------------------------
function Get-CurrentFolder {  # "  Presets folder: <path> (<source>)" -> <path>
    $line = (Invoke-Quiet { & $Exe folder }) -join ""
    if ($line -match '^\s*Presets folder:\s*(.*?)\s*\([^)]*\)\s*$') { return $Matches[1] }
    return ""
}

if ($env:DPP_PRESETS_DIR) {
    & $Exe folder $env:DPP_PRESETS_DIR
    if ($LASTEXITCODE -ne 0) { Say "Couldn't use $($env:DPP_PRESETS_DIR): change it later with  discord-presets folder <path>" }
} elseif (-not $env:CI -and [Environment]::UserInteractive -and -not [Console]::IsInputRedirected) {
    Say ""
    Say "Where should your presets be stored?"
    $answer = Read-Host "  Press Enter to keep $(Get-CurrentFolder), or type another folder"
    if ($answer -and $answer.Trim()) {
        & $Exe folder $answer.Trim()
        if ($LASTEXITCODE -ne 0) { Say "Couldn't use that folder: change it later with  discord-presets folder <path>" }
    }
}

# --- Tab completion -------------------------------------------------------------
# The script goes to a file (refreshed on every run); the profile only loads that
# file if it's there, so a new terminal doesn't have to start Python.
$Marker = "# discord-presets: Tab completion (added by its installer)"
$CompDir = Join-Path $env:APPDATA "discord-presets"
$CompFile = Join-Path $CompDir "completion.ps1"

function Get-ProfileInfo($exe) {
    # The profile path and the execution policy that applies to it, for one PowerShell
    # (Windows PowerShell and PowerShell 7 each have their own).
    $out = & $exe -NoProfile -Command '$PROFILE; (Get-ExecutionPolicy -List | Where-Object { $_.Scope -ne "Process" -and $_.ExecutionPolicy -ne "Undefined" } | Select-Object -First 1).ExecutionPolicy'
    $out = @($out)
    $policy = if ($out.Count -gt 1 -and $out[1]) { "$($out[1])" } elseif ($exe -eq "pwsh") { "RemoteSigned" } else { "Restricted" }
    return @{ Path = "$($out[0])"; Policy = $policy }
}

function Enable-Completion($exe, $label) {
    $info = Get-ProfileInfo $exe
    if (-not $info.Path) { return }
    if ($info.Policy -in @("Restricted", "AllSigned")) {
        Say "Tab completion: not turned on for $label, its profile can't run ($($info.Policy) execution policy)."
        Say "  To turn it on yourself, see `"Tab completion`" in README.md."
        return
    }
    if ((Test-Path $info.Path) -and (Select-String -Path $info.Path -SimpleMatch $Marker -Quiet)) {
        Say "Tab completion: on in $label."
        return
    }
    $enc = "Ascii"  # the lines are plain ASCII: append them in the file's own encoding
    if (Test-Path $info.Path) {
        $head = [IO.File]::ReadAllBytes($info.Path) | Select-Object -First 2
        if ($head.Count -eq 2 -and $head[0] -eq 0xFF -and $head[1] -eq 0xFE) { $enc = "Unicode" }
        if ($head.Count -eq 2 -and $head[0] -eq 0xFE -and $head[1] -eq 0xFF) { $enc = "BigEndianUnicode" }
    } else {
        New-Item -ItemType File -Path $info.Path -Force | Out-Null
    }
    $lines = @("", $Marker, "if (Test-Path `"`$env:APPDATA\discord-presets\completion.ps1`") { . `"`$env:APPDATA\discord-presets\completion.ps1`" }")
    Add-Content -Path $info.Path -Value $lines -Encoding $enc
    Say "Tab completion: turned on for $label, in $($info.Path)"
}

if ($env:DPP_NO_COMPLETION) {
    Say "Tab completion: skipped (DPP_NO_COMPLETION is set)."
} else {
    try {
        New-Item -ItemType Directory -Path $CompDir -Force | Out-Null
        $script = (& $Exe completion powershell) -join "`n"
        [IO.File]::WriteAllText($CompFile, $script + "`n")
        Enable-Completion "powershell" "Windows PowerShell"
        if (Get-Command pwsh -ErrorAction SilentlyContinue) { Enable-Completion "pwsh" "PowerShell 7" }
    } catch {
        Say "Tab completion: couldn't turn it on ($($_.Exception.Message)). The command itself works."
    }
}

Say ""
Say "Done! Open a new terminal and run:  discord-presets"
Say "Your presets are stored in:         $(Get-CurrentFolder)"
Say "  (to change it later:  discord-presets folder <path>)"
Say "To update:     discord-presets update   (it tells you when there's a new version)"
Say "To uninstall:  discord-presets uninstall   (asks before touching your presets)"
