# Wisp installer for Windows 10/11.
#
# One-line install (PowerShell):
#   irm https://raw.githubusercontent.com/LucasTao638/Wisp/main/install.ps1 | iex
#
# Or, from an unzipped download: double-click setup.bat (which runs this with -Local).
# You're asked where to install it (suggested: %LOCALAPPDATA%\Wisp). Scripted installs can set $env:WISP_DIR.
#
# What it does (no admin needed): a private Python 3.13 for Wisp (via uv), Wisp's packages, Windows-MCP (app control),
# Claude Code (Wisp's brain), then adds Start Menu / desktop shortcuts and starts Wisp.

param([switch]$Local)

$ErrorActionPreference = "Stop"
$Repo = "LucasTao638/Wisp"
$InstallDir = Join-Path $env:LOCALAPPDATA "Wisp"   # the suggested folder; you can pick another

function Say($text, $colour = "Cyan") { Write-Host $text -ForegroundColor $colour }
# Run an outside program (pip, uv, winget...). Many of them print progress on the error channel, which
# Windows PowerShell would otherwise treat as a failure. Judge them by their exit code instead.
function Run-Tool([string]$What, [scriptblock]$Command, [switch]$Quiet, [switch]$AllowFail) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $code = 1
    try {
        if ($Quiet) { & $Command 2>&1 | Out-Null } else { & $Command 2>&1 | ForEach-Object { Write-Host "$_" } }
        $code = $LASTEXITCODE
    } catch {
        Write-Host "$_"
    } finally {
        $ErrorActionPreference = $old
    }
    if ($code -ne 0 -and -not $AllowFail) { throw "$What failed (exit code $code). See the messages above." }
    return ($code -eq 0)
}

function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
    $extra = @("$env:USERPROFILE\.local\bin", "$env:LOCALAPPDATA\Python\bin", "$env:LOCALAPPDATA\Programs\Python\Launcher")
    foreach ($p in $extra) { if ((Test-Path $p) -and ($env:Path -notlike "*$p*")) { $env:Path += ";$p" } }
}

Say "`n=== Installing Wisp ===`n"

# ---------- choosing where Wisp goes ----------
$RegKey = "HKCU:\Software\Wisp"
$Personal = @("config.json", "secrets.bin", "secrets-fish.bin", "secrets-gemini.bin", "telemetry.json", "state.json", "timers.json", "focus.json", "phone.json",
              "routines.json", "feedback_outbox.json", "wisp.log", "jobs", "backups", "android.json", "bin")

function Get-SavedDir {
    try { return (Get-ItemProperty $RegKey -Name InstallDir -ErrorAction Stop).InstallDir } catch { return $null }
}

function Test-Writable($dir) {
    try {
        New-Item -ItemType Directory -Force -Path $dir -ErrorAction Stop | Out-Null
        $probe = Join-Path $dir ".wisp-write-test"
        Set-Content $probe "ok" -ErrorAction Stop
        Remove-Item $probe -Force
        return $true
    } catch { return $false }
}

function Pick-Folder($start) {
    Add-Type -AssemblyName System.Windows.Forms
    $dialog = New-Object System.Windows.Forms.FolderBrowserDialog
    $dialog.Description = "Choose where to install Wisp. A 'Wisp' folder will be made inside the one you pick."
    $dialog.ShowNewFolderButton = $true
    if ($start -and (Test-Path $start)) { $dialog.SelectedPath = $start }
    $owner = New-Object System.Windows.Forms.Form -Property @{ TopMost = $true }
    $result = $dialog.ShowDialog($owner)
    $owner.Dispose()
    if ($result -eq [System.Windows.Forms.DialogResult]::OK) { return $dialog.SelectedPath }
    return $null
}

function Choose-InstallDir($default, $here) {
    if ($env:WISP_DIR) { return $env:WISP_DIR }                      # for scripted installs
    $saved = Get-SavedDir
    if ($saved -and (Test-Path (Join-Path $saved "core.py"))) {      # already installed: update it where it is
        Say "Wisp is already installed in $saved - updating it there (your settings and memory are kept)."
        return $saved
    }
    while ($true) {
        Say "Wisp will be installed to:  $default" "White"
        $prompt = "Press Enter to accept, or type C to choose another folder"
        if ($here) { $prompt += " (or K to keep it in $here)" }
        $answer = Read-Host $prompt
        if ($here -and $answer -match '^\s*k') {
            $dir = $here
        } elseif ($answer -match '^\s*c') {
            $picked = Pick-Folder (Split-Path $default -Parent)
            if (-not $picked) { Say "No folder chosen." "Yellow"; continue }
            $dir = if ((Split-Path $picked -Leaf) -ieq "Wisp") { $picked } else { Join-Path $picked "Wisp" }
        } else {
            $dir = $default
        }
        if (Test-Writable $dir) { return $dir }
        Say "Can't save files in $dir (folders like Program Files need admin rights). Please pick another one." "Yellow"
    }
}

function Copy-Wisp($from, $to) {
    # Copies the program files. Personal files (settings, key, memory) are never overwritten.
    New-Item -ItemType Directory -Force -Path $to | Out-Null
    Get-ChildItem $from -Force | Where-Object { $Personal -notcontains $_.Name -and $_.Name -ne "__pycache__" } |
        ForEach-Object { Copy-Item $_.FullName $to -Recurse -Force }
}

# ---------- 1. Get the files ----------
if ($Local) {
    $here = Split-Path -Parent $MyInvocation.MyCommand.Path
    Say "[1/5] Choosing where to install Wisp..."
    $InstallDir = Choose-InstallDir $InstallDir $here
    if ((Resolve-Path $InstallDir).Path.TrimEnd('\') -ne (Resolve-Path $here).Path.TrimEnd('\')) {
        Copy-Wisp $here $InstallDir
    }
} else {
    Say "[1/5] Downloading the latest Wisp..."
    $release = Invoke-RestMethod "https://api.github.com/repos/$Repo/releases/latest" -Headers @{ "User-Agent" = "Wisp-installer" }
    $asset = $release.assets | Where-Object { $_.name -like "*windows*.zip" } | Select-Object -First 1
    if (-not $asset) { $asset = $release.assets | Where-Object { $_.name -like "*.zip" -and $_.name -notlike "*mac*" } | Select-Object -First 1 }
    if (-not $asset) { throw "The latest release has no zip attached." }
    $zip = Join-Path $env:TEMP $asset.name
    Invoke-WebRequest $asset.browser_download_url -OutFile $zip -UseBasicParsing
    $unpacked = Join-Path $env:TEMP "wisp-install"
    if (Test-Path $unpacked) { Remove-Item $unpacked -Recurse -Force }
    Expand-Archive $zip $unpacked -Force
    $source = Get-ChildItem $unpacked -Directory | Select-Object -First 1
    if (-not (Test-Path (Join-Path $source.FullName "core.py"))) { $source = Get-Item $unpacked }
    $InstallDir = Choose-InstallDir $InstallDir $null
    $oldPy = Join-Path $InstallDir ".venv\Scripts\python.exe"
    if ((Test-Path (Join-Path $InstallDir "core.py")) -and (Test-Path $oldPy)) {
        Run-Tool "Updating Wisp" { & $oldPy (Join-Path $InstallDir "updater.py") $zip } | Out-Null
    } elseif ((Test-Path (Join-Path $InstallDir "core.py")) -and (Get-Command py -ErrorAction SilentlyContinue)) {
        Run-Tool "Updating Wisp" { py -V:3.13 (Join-Path $InstallDir "updater.py") $zip } | Out-Null
    } else {
        Copy-Wisp $source.FullName $InstallDir
    }
}
New-Item -Path $RegKey -Force | Out-Null
Set-ItemProperty $RegKey -Name InstallDir -Value $InstallDir    # so updates go to the same place
# list Wisp in Settings > Apps, so it can be uninstalled like any other program (per-user: no admin)
$version = (Select-String -Path (Join-Path $InstallDir "app_info.py") -Pattern '^VERSION = "(.+)"' |
            Select-Object -First 1).Matches.Groups[1].Value
$apps = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Wisp"
New-Item -Path $apps -Force | Out-Null
Set-ItemProperty $apps -Name DisplayName -Value "Wisp"
Set-ItemProperty $apps -Name DisplayVersion -Value $version
Set-ItemProperty $apps -Name Publisher -Value "LucasTao638"
Set-ItemProperty $apps -Name InstallLocation -Value $InstallDir
Set-ItemProperty $apps -Name UninstallString -Value "cmd /c `"`"$(Join-Path $InstallDir 'uninstall.bat')`"`""
Set-ItemProperty $apps -Name NoModify -Value 1 -Type DWord
Set-ItemProperty $apps -Name NoRepair -Value 1 -Type DWord
Say "Wisp's files are in $InstallDir" "Green"

# ---------- 2. Python 3.13 (private to Wisp) ----------
# Wisp gets its own Python in its folder (.venv), downloaded by uv: no winget, no admin rights, and it
# doesn't touch any other Python on this PC.
Say "[2/5] Getting Python 3.13 for Wisp..."
Refresh-Path
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    # in its own PowerShell, so an error inside the uv installer can't close this one
    Run-Tool "Installing uv" { powershell -NoProfile -ExecutionPolicy Bypass -Command "`$env:UV_NO_MODIFY_PATH='1'; irm https://astral.sh/uv/install.ps1 | iex" } -AllowFail | Out-Null
    Refresh-Path
}
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw "Couldn't install uv (the tool that sets up Python). Check your internet connection and run this again."
}
$Venv = Join-Path $InstallDir ".venv"
$VenvPy = Join-Path $Venv "Scripts\python.exe"
$pyw = Join-Path $Venv "Scripts\pythonw.exe"
if (-not (Test-Path $VenvPy)) {
    Run-Tool "Setting up Python 3.13" { uv venv --python 3.13 $Venv } | Out-Null
}
if (-not (Run-Tool "Python check" { & $VenvPy -c "import tkinter" } -Quiet -AllowFail)) {
    throw "Wisp's Python is missing its window toolkit (tkinter). Delete the .venv folder in $InstallDir and run this again."
}
Say "Python is ready." "Green"

# ---------- 3. Python packages ----------
Say "[3/5] Installing Wisp's packages (voice, hotkeys, tray) - a few minutes the first time..."
Run-Tool "Installing Wisp's packages" { uv pip install --python $VenvPy -r (Join-Path $InstallDir "requirements.txt") } | Out-Null

# Voice packages need Microsoft's Visual C++ runtime. Most PCs have it; a fresh one may not.
if (-not (Test-Path "$env:WINDIR\System32\msvcp140.dll") -or -not (Test-Path "$env:WINDIR\System32\vcruntime140_1.dll")) {
    Say "Installing Microsoft's Visual C++ runtime (Windows will ask for permission)..." "Yellow"
    $arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "x64" }
    $redist = Join-Path $env:TEMP "vc_redist.$arch.exe"
    try {
        Invoke-WebRequest "https://aka.ms/vs/17/release/vc_redist.$arch.exe" -OutFile $redist -UseBasicParsing
        Start-Process $redist -ArgumentList "/install /quiet /norestart" -Verb RunAs -Wait
    } catch {
        Say "The Visual C++ runtime didn't install ($_). If Wisp's voice doesn't work, install it from https://aka.ms/vs/17/release/vc_redist.$arch.exe" "Yellow"
    }
}

# ---------- 4. Windows-MCP (app control) ----------
Say "[4/5] Installing app control (Windows-MCP)..."
$mcpOk = Run-Tool "Installing Windows-MCP (app control)" { uv tool install windows-mcp --python 3.13 --force } -AllowFail
if (-not $mcpOk) {
    # Most common cause: Wisp is still running, so Windows-MCP's files are in use and can't be replaced.
    Say "Windows-MCP didn't install (see the message above). Closing Wisp and trying once more..." "Yellow"
    Get-Process windows-mcp -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Get-CimInstance Win32_Process -Filter "Name like 'python%.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like "*app.py*" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 2
    $mcpOk = Run-Tool "Installing Windows-MCP (app control)" { uv tool install windows-mcp --python 3.13 --force } -AllowFail
}
if ($mcpOk) {
    Say "App control is installed." "Green"
} else {
    Say "App control (Windows-MCP) still didn't install. Wisp will still work, and will try to start it another way." "Yellow"
    Say "Please send the message above to the developer (Wisp menu > Send feedback)." "Yellow"
}

# ---------- 5. Claude Code ----------
Say "[5/5] Installing Claude Code (Wisp's brain)..."
Refresh-Path
$claudeExe = "$env:USERPROFILE\.local\bin\claude.exe"
if (-not (Get-Command claude -ErrorAction SilentlyContinue) -and -not (Test-Path $claudeExe)) {
    # Anthropic's official installer, in its own PowerShell so an error in it can't close this one
    Run-Tool "Installing Claude Code" { powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://claude.ai/install.ps1 | iex" } -AllowFail | Out-Null
    Refresh-Path
}
# make sure ~/.local/bin (Claude Code, uv) stays on PATH for next time
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
$localBin = "$env:USERPROFILE\.local\bin"
if ($userPath -notlike "*$localBin*") { [Environment]::SetEnvironmentVariable("Path", "$userPath;$localBin", "User") }
if ((Get-Command claude -ErrorAction SilentlyContinue) -or (Test-Path $claudeExe)) {
    Say "Claude Code is installed." "Green"
} else {
    Say "Claude Code didn't install here - no problem, Wisp's setup screen has an 'Install it for me' button." "Yellow"
}

# ---------- shortcuts ----------
$shell = New-Object -ComObject WScript.Shell
$places = @([Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Desktop"))
foreach ($folder in $places) {
    $lnk = $shell.CreateShortcut((Join-Path $folder "Wisp.lnk"))
    $lnk.TargetPath = $pyw
    $lnk.Arguments = "`"$(Join-Path $InstallDir 'app.py')`""
    $lnk.WorkingDirectory = $InstallDir
    $lnk.Description = "Wisp - voice assistant"
    $lnk.Save()
}
# "Start when I log in" shortcut from an older install: point it at Wisp's own Python too
$startup = Join-Path ([Environment]::GetFolderPath("Startup")) "Wisp.lnk"
if (Test-Path $startup) {
    $lnk = $shell.CreateShortcut($startup)
    $lnk.TargetPath = $pyw
    $lnk.Arguments = "`"$(Join-Path $InstallDir 'app.py')`" --startup"
    $lnk.WorkingDirectory = $InstallDir
    $lnk.Save()
}

# Windows can block desktop apps from using the microphone. Check, and open the right setting if so.
$micKeys = @("HKCU:\Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone",
             "HKCU:\Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone\NonPackaged",
             "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone")
$micBlocked = $micKeys | Where-Object { (Get-ItemProperty $_ -Name Value -ErrorAction SilentlyContinue).Value -eq "Deny" }
if ($micBlocked) {
    Say "Windows is blocking apps from using your microphone. Opening the setting:" "Yellow"
    Say "  turn on 'Microphone access' and 'Let desktop apps access your microphone'." "Yellow"
    Start-Process "ms-settings:privacy-microphone"
}

Say "`nDone! Starting Wisp - its setup screen connects Claude (no more typing commands).`n" "Green"
# close any copy of Wisp that's already running, then start the new one with its setup screen
Get-CimInstance Win32_Process -Filter "Name like 'python%.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*app.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Process $pyw -ArgumentList "`"$(Join-Path $InstallDir 'app.py')`" --setup" -WorkingDirectory $InstallDir
