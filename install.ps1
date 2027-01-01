# ARMSTRONG installer for Windows 10/11. Double-click "Install ARMSTRONG.cmd" to run this.
# (ASCII only on purpose: Windows PowerShell 5.1 misreads other characters in scripts.)
param([string]$Dest = "", [switch]$Unattended)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
try { $Host.UI.RawUI.BackgroundColor = "Black"; $Host.UI.RawUI.ForegroundColor = "Green"; $Host.UI.RawUI.WindowTitle = "ARMSTRONG SETUP" } catch {}
try { Clear-Host } catch {}
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch {}

$script:lineLen = 0
function Width { try { return [Math]::Max(60, $Host.UI.RawUI.WindowSize.Width - 1) } catch { return 100 } }
function Type-Out([string]$text, [string]$color = "Green", [int]$ms = 4) {
    foreach ($ch in $text.ToCharArray()) { Write-Host -NoNewline $ch -ForegroundColor $color; Start-Sleep -Milliseconds $ms }
    Write-Host ""
}
function Step([string]$text) {
    $s = "  [....] $text"; $script:lineLen = $s.Length
    Write-Host -NoNewline "  [....] " -ForegroundColor DarkGreen; Write-Host -NoNewline $text -ForegroundColor Green
}
function Clear-Line { if ($script:lineLen -gt 0) { Write-Host -NoNewline ("`r" + (" " * [Math]::Min($script:lineLen, (Width))) + "`r") }; $script:lineLen = 0 }
function Ok([string]$text) { Clear-Line; Write-Host -NoNewline "  [ OK ] " -ForegroundColor Green; Write-Host $text -ForegroundColor DarkGreen }
function Warn([string]$text) { Clear-Line; Write-Host "  [ !! ] $text" -ForegroundColor Yellow }
function Fail([string]$text) { Clear-Line; Write-Host ""; Write-Host "  [FAIL] $text" -ForegroundColor Red; Write-Host ""; if (-not $Unattended) { Read-Host "  Press Enter to close" }; exit 1 }
function Ask([string]$q) { if ($Unattended) { return $true }; $a = Read-Host "  $q [Y/n]"; return ($a -eq "" -or $a -match "^[Yy]") }
function Size([double]$b) { if ($b -lt 0) { "?" } elseif ($b -ge 1GB) { "{0:N1} GB" -f ($b / 1GB) } elseif ($b -ge 1MB) { "{0:N1} MB" -f ($b / 1MB) } else { "{0:N0} KB" -f ($b / 1KB) } }

# ---------------------------------------------------------------- download with a progress bar
function Get-File([string]$url, [string]$out, [string]$label) {
    $req = [System.Net.HttpWebRequest]::Create($url)
    $req.UserAgent = "ARMSTRONG-installer"; $req.AllowAutoRedirect = $true; $req.Timeout = 30000; $req.ReadWriteTimeout = 60000
    $resp = $req.GetResponse()
    $total = $resp.ContentLength
    $in = $resp.GetResponseStream()
    $fs = [System.IO.File]::Create($out)
    $buf = New-Object byte[] 262144
    $done = 0; $sw = [Diagnostics.Stopwatch]::StartNew(); $last = -1000
    try {
        while (($n = $in.Read($buf, 0, $buf.Length)) -gt 0) {
            $fs.Write($buf, 0, $n); $done += $n
            if ($sw.ElapsedMilliseconds - $last -ge 150) {
                $last = $sw.ElapsedMilliseconds
                $speed = $done / [Math]::Max(0.001, $sw.Elapsed.TotalSeconds)
                if ($total -gt 0) {
                    $pct = [int](100 * $done / $total); $fill = [int](24 * $done / $total)
                    $eta = [int](($total - $done) / [Math]::Max(1, $speed))
                    $line = "  [{0}{1}] {2,3}%  {3} of {4}  {5}/s  ETA {6}:{7:D2}" -f ("#" * $fill), ("." * (24 - $fill)), $pct, (Size $done), (Size $total), (Size $speed), [int][Math]::Floor($eta / 60), ($eta % 60)
                } else {
                    $line = "  [ downloading ]  {0}  {1}/s" -f (Size $done), (Size $speed)
                }
                $line = $line.PadRight([Math]::Min((Width), 100)).Substring(0, [Math]::Min((Width), 100))
                Write-Host -NoNewline "`r$line" -ForegroundColor Green
                $script:lineLen = $line.Length
            }
        }
    } finally { $fs.Close(); $in.Close(); $resp.Close() }
    Clear-Line
    Ok ("{0}  ({1} in {2:N0} s)" -f $label, (Size $done), $sw.Elapsed.TotalSeconds)
}

# ---------------------------------------------------------------- pip with visible progress
function Pip-Install([string]$vpy, [string[]]$pkgs, [string]$what) {
    $ErrorActionPreference = "Continue"   # pip writes warnings to stderr; that must not stop the installer
    Write-Host "  [....] $what" -ForegroundColor Green
    $n = 0
    $global:LASTEXITCODE = 1
    & $vpy -m pip install --disable-pip-version-check --no-color --progress-bar off @pkgs 2>&1 | ForEach-Object {
        $l = "$_"
        if ($l -match "^\s*Downloading (\S+?)(?:-py\d.*|-cp\d.*)?\.whl \(([^)]+)\)" -and $l -notmatch "metadata") {
            $n++; Write-Host ("         get  {0,-38} {1}" -f $matches[1], $matches[2]) -ForegroundColor DarkGreen
        } elseif ($l -match "^\s*Downloading (\S+?)\.tar\.gz \(([^)]+)\)") {
            $n++; Write-Host ("         get  {0,-38} {1}" -f $matches[1], $matches[2]) -ForegroundColor DarkGreen
        } elseif ($l -match "^Using cached (\S+?)-py") {
            Write-Host ("         have {0}" -f $matches[1]) -ForegroundColor DarkGreen
        } elseif ($l -match "^Installing collected packages") {
            Write-Host "         unpacking..." -ForegroundColor DarkGreen
        } elseif ($l -match "^(ERROR|error):") {
            Write-Host "         $l" -ForegroundColor Yellow
        }
    }
    return $LASTEXITCODE
}

# ---------------------------------------------------------------- folders
function Free-Space([string]$path) {
    try { $root = [System.IO.Path]::GetPathRoot([System.IO.Path]::GetFullPath($path)); return (New-Object System.IO.DriveInfo($root)).AvailableFreeSpace } catch { return -1 }
}
function Pick-Folder([string]$title, [string]$start) {
    try {
        Add-Type -AssemblyName System.Windows.Forms
        $d = New-Object System.Windows.Forms.FolderBrowserDialog
        $d.Description = $title; $d.ShowNewFolderButton = $true
        if (Test-Path $start) { $d.SelectedPath = $start }
        $owner = New-Object System.Windows.Forms.Form -Property @{ TopMost = $true }
        if ($d.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) { return $d.SelectedPath }
        return $null
    } catch {
        $typed = Read-Host "  Type the folder (blank = keep the current one)"
        if ($typed.Trim()) { return $typed.Trim().Trim('"') } else { return $null }
    }
}
function Check-Writable([string]$dir) {
    try {
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
        $t = Join-Path $dir ".armstrong-write-test"
        New-Item -ItemType Directory -Force -Path $t | Out-Null
        Set-Content -Path (Join-Path $t "test.txt") -Value "ok"
        Remove-Item -Recurse -Force $t; return $true
    } catch { return $false }
}

$banner = @'

     _    ____  __  __ ____ _____ ____   ___  _   _  ____
    / \  |  _ \|  \/  / ___|_   _|  _ \ / _ \| \ | |/ ___|
   / _ \ | |_) | |\/| \___ \ | | | |_) | | | |  \| | |  _
  / ___ \|  _ <| |  | |___) || | |  _ <| |_| | |\  | |_| |
 /_/   \_\_| \_\_|  |_|____/ |_| |_| \_\\___/|_| \_|\____|

'@
# ---------------------------------------------------------------- the progress board
# Every step is listed at the top of the screen, ticked off as it finishes, with what was installed and where.
$Steps = [ordered]@{
    check   = @{ n = 1; name = "Check this computer";  state = " "; note = "" }
    places  = @{ n = 2; name = "Choose folders";       state = " "; note = "" }
    python  = @{ n = 3; name = "Python";               state = " "; note = "" }
    ollama  = @{ n = 4; name = "Ollama (runs the AI)"; state = " "; note = "" }
    copy    = @{ n = 5; name = "ARMSTRONG program";    state = " "; note = "" }
    pkgs    = @{ n = 6; name = "Packages";             state = " "; note = "" }
    links   = @{ n = 7; name = "Shortcuts";            state = " "; note = "" }
    setup   = @{ n = 8; name = "First-time setup";     state = " "; note = "name, AI model, extras" }
}
$script:boardShown = $false
function Board([string]$active = "") {
    if ($active) { foreach ($k in @($Steps.Keys)) { if ($k -eq $active) { $Steps[$k].state = ">" } } }
    try { Clear-Host } catch {}
    Write-Host ""
    Write-Host "  A R M S T R O N G   S E T U P" -ForegroundColor Green
    Write-Host "  ==========================================================================" -ForegroundColor DarkGreen
    $doneCount = 0
    foreach ($k in $Steps.Keys) {
        $st = $Steps[$k]
        $mark = switch ($st.state) { "X" { "[X]" } "-" { "[-]" } "!" { "[!]" } ">" { "[>]" } default { "[ ]" } }
        $col = switch ($st.state) { "X" { "Green" } ">" { "White" } "!" { "Yellow" } "-" { "DarkYellow" } default { "DarkGreen" } }
        if ($st.state -in @("X", "-")) { $doneCount++ }
        Write-Host -NoNewline ("   {0} {1}. {2,-22}" -f $mark, $st.n, $st.name) -ForegroundColor $col
        Write-Host $st.note -ForegroundColor DarkGreen
    }
    $total = $Steps.Count; $fill = [int](40 * $doneCount / $total)
    Write-Host ("   progress [{0}{1}] {2} of {3} done" -f ("#" * $fill), ("." * (40 - $fill)), $doneCount, $total) -ForegroundColor Green
    Write-Host "  ==========================================================================" -ForegroundColor DarkGreen
    Write-Host "   [X] done   [>] working on it now   [-] skipped   [!] needs attention" -ForegroundColor DarkGreen
    Write-Host ""
    if ($active) { Write-Host ("  STEP {0} OF {1}: {2}" -f $Steps[$active].n, $total, $Steps[$active].name.ToUpper()) -ForegroundColor Green; Write-Host "" }
}
function Done([string]$k, [string]$note, [string]$state = "X") { $Steps[$k].state = $state; $Steps[$k].note = $note }
function Fail([string]$text) {
    foreach ($k in @($Steps.Keys)) { if ($Steps[$k].state -eq ">") { $Steps[$k].state = "!"; $Steps[$k].note = "stopped here" } }
    Board; Write-Host "  [FAIL] $text" -ForegroundColor Red; Write-Host ""
    if (-not $Unattended) { Read-Host "  Press Enter to close" }; exit 1
}
function Find-Ollama {
    try { $c = (Get-Command ollama -ErrorAction SilentlyContinue).Source; if ($c) { return $c } } catch {}
    $dirs = @("$env:LOCALAPPDATA\Programs\Ollama")
    # a freshly installed Ollama is on the user PATH in the registry before this window sees it
    $dirs += ([Environment]::GetEnvironmentVariable("Path", "User") -split ";") | Where-Object { $_ -match "ollama" }
    foreach ($root in @("HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*", "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*")) {
        try { Get-ItemProperty $root -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like "Ollama*" -and $_.InstallLocation } | ForEach-Object { $dirs += $_.InstallLocation } } catch {}
    }
    foreach ($d in $dirs) { if ($d -and (Test-Path (Join-Path $d "ollama.exe"))) { return (Join-Path $d "ollama.exe") } }
    return $null
}
function Find-PyReg {
    # python.org installs register themselves here even when they aren't on PATH
    $found = @()
    foreach ($v in @("3.12", "3.13", "3.11", "3.14")) {
        foreach ($hive in @("HKCU:", "HKLM:")) {
            try {
                $ip = Get-ItemProperty "$hive\Software\Python\PythonCore\$v\InstallPath" -ErrorAction SilentlyContinue
                $exe = if ($ip.ExecutablePath) { $ip.ExecutablePath } elseif ($ip.'(default)') { Join-Path $ip.'(default)' "python.exe" } else { $null }
                if ($exe -and (Test-Path $exe)) { $found += $exe }
            } catch {}
        }
    }
    return $found
}
function Wait-Ollama([int]$seconds = 40) {
    $end = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $end) {
        # straight to Ollama on this PC, never through a proxy (VPN apps and antivirus web shields add one)
        try { $wc = New-Object System.Net.WebClient; $wc.Proxy = $null; [void]$wc.DownloadString("http://127.0.0.1:11434/api/version"); return $true } catch {}
        Start-Sleep -Milliseconds 700
    }
    return $false
}
function Run-Installer([string]$file, [string[]]$args2) {
    # wait for the installer itself only (not for apps it starts at the end, such as Ollama's window)
    $p = Start-Process -FilePath $file -ArgumentList $args2 -PassThru
    $spin = "|/-\"; $i = 0
    while (-not $p.HasExited) { Write-Host -NoNewline ("`r  [ {0}  ] installing... {1} s" -f $spin[$i % 4], [int]((Get-Date) - $p.StartTime).TotalSeconds) -ForegroundColor Green; $script:lineLen = 40; Start-Sleep -Milliseconds 250; $i++ }
    Clear-Line
    return $p.ExitCode
}

Write-Host $banner -ForegroundColor Green
Type-Out "  >> SYSTEM INSTALLER   ::   LOCAL AI TERMINAL HUB" "Green" 6
Type-Out "  >> Nothing you set up leaves this computer." "DarkGreen" 2
Start-Sleep -Milliseconds 500

$src = $PSScriptRoot
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) "armstrong-setup"
New-Item -ItemType Directory -Force -Path $tmp | Out-Null

# ---------------------------------------------------------------- 1. what's already here
Board "check"
Step "Looking for Python and Ollama..."
$py = $null; $pyver = ""
$rec = @{ python_by_armstrong = $false; ollama_by_armstrong = $false; models_env_by_armstrong = $false; python = "" }
$recFile0 = Join-Path $(if ($Dest) { $Dest } else { Join-Path $env:LOCALAPPDATA "Programs\ARMSTRONG" }) "install-record.json"
try { $old = Get-Content $recFile0 -Raw | ConvertFrom-Json; foreach ($p in $old.PSObject.Properties) { $rec[$p.Name] = $p.Value } } catch {}
$storePy = $false
$cands = @(@("py", "-3.12"), @("py", "-3.13"), @("py", "-3.11"), @("py", "-3.14"), @("py", "-3"), @("python"))
foreach ($c in @("Python312", "Python313", "Python311", "Python314")) { $cands += ,@("$env:LOCALAPPDATA\Programs\Python\$c\python.exe") }
foreach ($r in (Find-PyReg)) { $cands += ,@($r) }
foreach ($cand in $cands) {
    try {
        $v = & $cand[0] $cand[1..9] -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $v -and [version]$v -ge [version]"3.10") {
            $exe = (& $cand[0] $cand[1..9] -c "import sys; print(sys.executable)").Trim()
            # the Microsoft Store Python runs in a sandbox (it hides files in a private folder and misbehaves in
            # terminal apps), so ARMSTRONG only uses the normal python.org Python
            if ($exe -match "WindowsApps|\\Packages\\PythonSoftwareFoundation") { $storePy = $true; continue }
            $py = $exe; $pyver = $v; break
        }
    } catch {}
}
$ollama = Find-Ollama
Done "check" ("Python " + $(if ($py) { "$pyver found" } else { "missing" }) + ", Ollama " + $(if ($ollama) { "found" } else { "missing" }))

# ---------------------------------------------------------------- 2. choose where things go
$dest = if ($Dest) { $Dest } else { Join-Path $env:LOCALAPPDATA "Programs\ARMSTRONG" }
# updating? keep the folder ARMSTRONG is already installed in (found from its desktop shortcut)
try {
    $old = Join-Path ([Environment]::GetFolderPath("Desktop")) "ARMSTRONG.lnk"
    if (-not $Dest -and (Test-Path $old)) {
        $t = (New-Object -ComObject WScript.Shell).CreateShortcut($old).TargetPath
        if ($t -and (Test-Path $t)) { $dest = Split-Path $t }
    }
} catch {}
$models = if ([Environment]::GetEnvironmentVariable("OLLAMA_MODELS", "User")) { [Environment]::GetEnvironmentVariable("OLLAMA_MODELS", "User") } else { Join-Path $env:USERPROFILE ".ollama\models" }
$ollamaDir = Join-Path $env:LOCALAPPDATA "Programs\Ollama"
$modelsChanged = $false
$msg = ""
while (-not $Unattended) {
    Board "places"
    if ($msg) { Warn $msg; Write-Host ""; $msg = "" }
    Write-Host ("   1) ARMSTRONG          {0}" -f $dest) -ForegroundColor Green
    Write-Host ("                         about 60 MB, {0} free on that drive" -f (Size (Free-Space $dest))) -ForegroundColor DarkGreen
    Write-Host ("   2) AI models          {0}" -f $models) -ForegroundColor Green
    Write-Host ("                         4-20 GB per model, {0} free on that drive" -f (Size (Free-Space $models))) -ForegroundColor DarkGreen
    if (-not $ollama) {
        Write-Host ("   3) Ollama (runs AI)   {0}" -f $ollamaDir) -ForegroundColor Green
        Write-Host ("                         about 2-5 GB, {0} free on that drive" -f (Size (Free-Space $ollamaDir))) -ForegroundColor DarkGreen
    } else {
        Write-Host ("      Ollama             already installed: {0}" -f (Split-Path $ollama)) -ForegroundColor DarkGreen
    }
    Write-Host ""
    $c = Read-Host "  Press Enter to install here, or type 1, 2$(if (-not $ollama) { ' or 3' }) to change a location"
    if ($c -eq "") {
        $bad = @()
        if (-not (Check-Writable $dest)) { $bad += "1) $dest" }
        if ($modelsChanged -and -not (Check-Writable $models)) { $bad += "2) $models" }
        if (-not $ollama -and $ollamaDir -ne (Join-Path $env:LOCALAPPDATA "Programs\Ollama") -and -not (Check-Writable $ollamaDir)) { $bad += "3) $ollamaDir" }
        if (-not $bad) { break }
        $msg = "Windows won't let this account write there: " + ($bad -join ", ") + ". Pick another folder (your own drive or user folder works; Program Files doesn't)."
        continue
    }
    if ($c -eq "1") {
        $p = Pick-Folder "Choose where to install ARMSTRONG (a folder called ARMSTRONG is made inside it)" (Split-Path $dest)
        if ($p) { $dest = if ((Split-Path $p -Leaf) -eq "ARMSTRONG") { $p } else { Join-Path $p "ARMSTRONG" } }
    } elseif ($c -eq "2") {
        $p = Pick-Folder "Choose where to keep AI models (a folder called 'AI models' is made inside it)" $models
        if ($p) {
            $isModels = ((Split-Path $p -Leaf) -eq "AI models") -or (Test-Path (Join-Path $p "manifests"))
            $models = if ($isModels) { $p } else { Join-Path $p "AI models" }
            $modelsChanged = $true
        }
    } elseif ($c -eq "3" -and -not $ollama) {
        $p = Pick-Folder "Choose where to install Ollama" (Split-Path $ollamaDir)
        if ($p) { $ollamaDir = if ((Split-Path $p -Leaf) -eq "Ollama") { $p } else { Join-Path $p "Ollama" } }
    }
}
if (-not (Check-Writable $dest)) { Fail "Can't write to $dest. Run the installer again and pick a folder you own (not Program Files)." }
if ((Free-Space $models) -ge 0 -and (Free-Space $models) -lt 6GB) { Warn ("Only {0} free where AI models go. The smallest model fits, bigger ones (4-6 GB) may not." -f (Size (Free-Space $models))); Start-Sleep -Seconds 3 }
if ($modelsChanged) { $rec.models_env_by_armstrong = $true }
# models already downloaded to the old folder would vanish from Ollama when the folder changes: offer to bring them along
$oldModels = if ([Environment]::GetEnvironmentVariable("OLLAMA_MODELS", "User")) { [Environment]::GetEnvironmentVariable("OLLAMA_MODELS", "User") } else { Join-Path $env:USERPROFILE ".ollama\models" }
if ($modelsChanged -and ($oldModels -ne $models) -and (Test-Path (Join-Path $oldModels "manifests"))) {
    $have = (Get-ChildItem -LiteralPath $oldModels -Recurse -Force -File -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum
    if ($have -gt 0) {
        Warn ("You already have AI models in {0} ({1}). Ollama only looks in one folder, so they'd disappear from it after this change." -f $oldModels, (Size $have))
        if (Ask "Move them to $models now? (No = keep using the old folder instead)") {
            Step "Moving your AI models (this can take a minute)..."
            Get-Process -Name "ollama*" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
            New-Item -ItemType Directory -Force -Path $models | Out-Null
            & robocopy $oldModels $models /E /MOVE /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
            Ok "Moved your models to $models"
        } else { $models = $oldModels; $modelsChanged = $false; Ok "Keeping your models in $oldModels" }
    }
}
if ($modelsChanged) { [Environment]::SetEnvironmentVariable("OLLAMA_MODELS", $models, "User"); $env:OLLAMA_MODELS = $models }
Done "places" "program $dest, models $models"

# ---------------------------------------------------------------- 3. Python
Board "python"
if (-not $py) {
    if ($storePy) { Warn "Only the Microsoft Store version of Python is installed. It doesn't work properly with terminal apps like ARMSTRONG, so ARMSTRONG installs its own copy of the normal Python (python.org, about 27 MB). Your Store Python is left alone." }
    else { Warn "Python isn't installed. ARMSTRONG needs it (free, from python.org, about 27 MB)." }
    if (Ask "Download and install Python 3.12 now?") {
        $arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "amd64" }
        $inst = Join-Path $tmp "python-3.12.10-$arch.exe"
        try { Get-File "https://www.python.org/ftp/python/3.12.10/python-3.12.10-$arch.exe" $inst "Python 3.12 downloaded" }
        catch { Fail "Couldn't download Python: $($_.Exception.Message). Install it from python.org, then run this again." }
        Write-Host "  [....] Installing Python (about a minute)..." -ForegroundColor Green
        $code = Run-Installer $inst @("/quiet", "InstallAllUsers=0", "PrependPath=1", "Include_test=0", "Include_launcher=0", "Shortcuts=0", "AssociateFiles=0")
        $py = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
        if (-not (Test-Path $py)) { $py = (Find-PyReg | Select-Object -First 1) }      # already there, or put somewhere else
        # 0 = done, 3010 = done (Windows wants a restart some time), 1638 = this Python was already installed
        if (($code -notin @(0, 3010, 1638)) -or -not $py -or -not (Test-Path $py)) { Fail "Python didn't install (code $code). Install Python 3.12 from python.org (tick 'Add python.exe to PATH'), then run this again." }
        Remove-Item $inst -Force -ErrorAction SilentlyContinue
        $rec.python_by_armstrong = $true; $rec.python = $py
        Done "python" "installed 3.12: $(Split-Path $py)"
    } else { Fail "ARMSTRONG needs Python. Install it from python.org, then run this again." }
} else { Done "python" "$pyver already installed: $(Split-Path $py)" }

# ---------------------------------------------------------------- 4. Ollama
Board "ollama"
if (-not $ollama) {
    Warn "Ollama isn't installed. It's the engine that runs the AI on this computer."
    if (Ask "Download and install Ollama now? (you can skip and install it later from ollama.com)") {
        $inst = Join-Path $tmp "OllamaSetup.exe"
        try {
            Write-Host "  [....] Downloading Ollama (about 2 GB: it includes support for NVIDIA/AMD graphics cards)" -ForegroundColor Green
            Get-File "https://ollama.com/download/OllamaSetup.exe" $inst "Ollama downloaded"
            Write-Host "  [....] Installing Ollama to $ollamaDir" -ForegroundColor Green
            $code = Run-Installer $inst @("/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/DIR=`"$ollamaDir`"")
            Remove-Item $inst -Force -ErrorAction SilentlyContinue
            $ollama = Find-Ollama
            if ($code -eq 0 -and $ollama) {
                $rec.ollama_by_armstrong = $true
                # Ollama's installer opens its app full screen: close that and run just the engine, with no window
                Start-Sleep -Seconds 2
                Get-Process -Name "ollama app" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
                if (-not (Get-Process -Name "ollama" -ErrorAction SilentlyContinue)) { Start-Process $ollama -ArgumentList "serve" -WindowStyle Hidden }
                Step "Waiting for Ollama to start..."
                $up = Wait-Ollama
                Done "ollama" ("installed: $(Split-Path $ollama)" + $(if ($up) { ", running" } else { " (starts with Windows)" }))
            } else { Done "ollama" "installer stopped (code $code): get it later from ollama.com" "!" }
        } catch { Done "ollama" "download failed: get it later from ollama.com" "!" }
    } else { Done "ollama" "skipped: the AI needs it (ollama.com)" "-" }
} else {
    if ($modelsChanged -and (Get-Process -Name "ollama*" -ErrorAction SilentlyContinue)) {
        Step "Restarting Ollama so it uses the new models folder..."
        Get-Process -Name "ollama*" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 1
        Start-Process $ollama -ArgumentList "serve" -WindowStyle Hidden    # the engine only: the Ollama app would open a full-screen window
        [void](Wait-Ollama 20)
    }
    Done "ollama" "already installed: $(Split-Path $ollama)"
}

# ---------------------------------------------------------------- 5. Copy the program
Board "copy"
Step "Copying ARMSTRONG to $dest ..."
New-Item -ItemType Directory -Force -Path $dest | Out-Null
if (Test-Path "$dest\armstrong") { Remove-Item -Recurse -Force "$dest\armstrong" }
Copy-Item -Recurse -Force "$src\armstrong" "$dest\armstrong"
foreach ($f in @("requirements.txt", "requirements-windows.txt", "ARMSTRONG.cmd", "README.txt", "distribution.json", "uninstall.ps1")) {
    if (Test-Path "$src\$f") { Copy-Item -Force "$src\$f" "$dest\$f" }
}
Done "copy" $dest

# ---------------------------------------------------------------- 6. Private Python environment + packages
Board "pkgs"
Step "Making ARMSTRONG's own Python environment (keeps its packages separate from anything else)..."
# an environment made from the Store Python (older ARMSTRONG installs) is rebuilt with the normal one
if ((Test-Path "$dest\venv\pyvenv.cfg") -and ((Get-Content "$dest\venv\pyvenv.cfg" -Raw) -match "WindowsApps|PythonSoftwareFoundation")) {
    Step "Rebuilding ARMSTRONG's Python environment with the normal Python..."
    Remove-Item -Recurse -Force "$dest\venv"
}
if (-not (Test-Path "$dest\venv\Scripts\python.exe")) { $ErrorActionPreference = "Continue"; & $py -m venv "$dest\venv"; $ErrorActionPreference = "Stop" }
$vpy = "$dest\venv\Scripts\python.exe"
if (-not (Test-Path $vpy)) { Fail "Couldn't create the Python environment in $dest." }
$ErrorActionPreference = "Continue"; & $vpy -m pip install -q --disable-pip-version-check --upgrade pip 2>&1 | Out-Null; $ErrorActionPreference = "Stop"
Ok "Python environment: $dest\venv"
if ((Pip-Install $vpy @("-r", "$dest\requirements.txt") "Downloading ARMSTRONG's packages (about 15 MB)...") -ne 0) { Fail "Couldn't download ARMSTRONG's packages. Check your internet connection." }
Ok "Packages installed"
$viz = (Pip-Install $vpy @("PyAudioWPatch>=0.2.12") "Adding the audio visualizer...") -eq 0
Done "pkgs" ("textual, pyfiglet, pillow" + $(if ($viz) { ", visualizer" } else { " (visualizer unavailable for this Python)" }))

# ---------------------------------------------------------------- 7. Shortcuts + uninstaller
Board "links"
Step "Creating shortcuts..."
$shell = New-Object -ComObject WScript.Shell
$icon = if (Test-Path "$dest\armstrong\assets\armstrong.ico") { "$dest\armstrong\assets\armstrong.ico,0" } else { "$env:SystemRoot\System32\cmd.exe,0" }
# Windows Terminal: an ARMSTRONG profile (lander icon on the tab, black background). It's a 'fragment' file, so
# Windows Terminal's own settings are never edited, and the uninstaller just deletes it.
try {
    $frag = Join-Path $env:LOCALAPPDATA "Microsoft\Windows Terminal\Fragments\ARMSTRONG"
    New-Item -ItemType Directory -Force -Path $frag | Out-Null
    $prof = [ordered]@{ profiles = @([ordered]@{
        guid = "{6f1c2a4e-3b7d-4e59-9a2c-5d8e0b1f7a33}"; name = "ARMSTRONG"; commandline = "`"$dest\venv\Scripts\python.exe`" -m armstrong --launched"
        startingDirectory = $dest; icon = "$dest\armstrong\assets\armstrong.png"; tabTitle = "ARMSTRONG"; suppressApplicationTitle = $true
        background = "#000000"; environment = @{ PYTHONPATH = $dest; PYTHONUTF8 = "1" } }) }
    [System.IO.File]::WriteAllText((Join-Path $frag "armstrong.json"), ($prof | ConvertTo-Json -Depth 5), (New-Object System.Text.UTF8Encoding($false)))
} catch {}
$hotkey = ""     # keep the open-anywhere hotkey chosen in Settings when reinstalling (its helper is set up after the packages)
try { $sj = Get-Content (Join-Path $env:APPDATA "ARMSTRONG\settings.json") -Raw | ConvertFrom-Json; if ($sj.hotkey) { $hotkey = [string]$sj.hotkey } } catch {}
foreach ($dir in @([Environment]::GetFolderPath("Desktop"), (Join-Path ([Environment]::GetFolderPath("StartMenu")) "Programs"))) {
    $lnk = $shell.CreateShortcut((Join-Path $dir "ARMSTRONG.lnk"))
    $lnk.TargetPath = "$dest\ARMSTRONG.cmd"; $lnk.WorkingDirectory = $dest; $lnk.Description = "ARMSTRONG local AI hub"
    $lnk.IconLocation = $icon
    $lnk.Save()
}
# Start menu only: a troubleshooting shortcut that starts ARMSTRONG with nothing running in the background
$lnk = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath("StartMenu")) "Programs\ARMSTRONG (safe mode).lnk"))
$lnk.TargetPath = "$dest\ARMSTRONG.cmd"; $lnk.Arguments = "--safe"; $lnk.WorkingDirectory = $dest
$lnk.IconLocation = $icon; $lnk.Save()
$un = @'
@echo off
rem Opens the uninstaller, where you pick exactly what to remove (program, settings, AI models, Ollama, Python).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall.ps1"
'@
Set-Content -Path "$dest\Uninstall ARMSTRONG.cmd" -Value $un -Encoding ASCII
# open-anywhere hotkey: a tiny helper started at sign-in waits for the key (shortcut hotkeys were unreliable)
$hkLink = Join-Path ([Environment]::GetFolderPath("Startup")) "ARMSTRONG hotkey.lnk"
$pyw = Join-Path $dest "venv\Scripts\pythonw.exe"
if ($hotkey -and $hotkey -ne "F12" -and (Test-Path $pyw)) {
    $l = $shell.CreateShortcut($hkLink); $l.TargetPath = $pyw; $l.Arguments = "-m armstrong.hotkey_helper"; $l.WorkingDirectory = $dest
    $l.Description = "ARMSTRONG open-anywhere hotkey"; $l.WindowStyle = 7; $l.Save()
    try { Start-Process -FilePath $pyw -ArgumentList "-m", "armstrong.hotkey_helper" -WorkingDirectory $dest -WindowStyle Hidden } catch {}
} elseif (Test-Path $hkLink) { Remove-Item -LiteralPath $hkLink -Force -ErrorAction SilentlyContinue }
try { $rec | ConvertTo-Json | Set-Content -Path "$dest\install-record.json" -Encoding ASCII } catch {}
# list ARMSTRONG in Windows Settings > Apps, like any other program (per user: no admin needed)
try {
    $ver = "1.0"
    try { $ver = ([regex]::Match((Get-Content "$dest\armstrong\__init__.py" -Raw), 'VERSION = "([^"]+)"')).Groups[1].Value } catch {}
    $k = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ARMSTRONG"
    New-Item -Path $k -Force | Out-Null
    $kb = [int]((Get-ChildItem -LiteralPath $dest -Recurse -Force -File -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum / 1KB)
    $vals = [ordered]@{ DisplayName = "ARMSTRONG"; DisplayVersion = $ver; Publisher = "ARMSTRONG"; InstallLocation = $dest
        DisplayIcon = "$dest\armstrong\assets\armstrong.ico"; UninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$dest\uninstall.ps1`"" }
    foreach ($n in $vals.Keys) { Set-ItemProperty -Path $k -Name $n -Value $vals[$n] }
    foreach ($n in @("NoModify", "NoRepair")) { New-ItemProperty -Path $k -Name $n -Value 1 -PropertyType DWord -Force | Out-Null }
    New-ItemProperty -Path $k -Name "EstimatedSize" -Value $kb -PropertyType DWord -Force | Out-Null
} catch {}
Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
Done "links" "Desktop + Start menu, and in Settings > Apps (to uninstall)"

# settings made while the Store Python was used live in its sandbox: bring them to the normal place
$realData = Join-Path $env:APPDATA "ARMSTRONG"
if (-not (Test-Path $realData)) {
    $boxed = Get-ChildItem "$env:LOCALAPPDATA\Packages" -Directory -Filter "PythonSoftwareFoundation.Python.*" -ErrorAction SilentlyContinue |
             ForEach-Object { Join-Path $_.FullName "LocalCache\Roaming\ARMSTRONG" } | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($boxed) { Copy-Item -Recurse -Force $boxed $realData; Ok "Moved your ARMSTRONG settings out of the Store Python's private folder" }
}

# ---------------------------------------------------------------- summary, then first-time setup
Board "setup"
Write-Host "  EVERYTHING IS INSTALLED" -ForegroundColor Green
Write-Host ("    ARMSTRONG      {0}" -f $dest) -ForegroundColor Green
Write-Host ("    Your settings  {0}   (private, stays on this computer)" -f (Join-Path $env:APPDATA "ARMSTRONG")) -ForegroundColor Green
Write-Host ("    AI models      {0}" -f $models) -ForegroundColor Green
Write-Host ("    Ollama         {0}" -f $(if ($ollama) { Split-Path $ollama } else { "not installed (get it from ollama.com)" })) -ForegroundColor Green
Write-Host ("    Python         {0}" -f (Split-Path $py)) -ForegroundColor Green
Write-Host ""
Write-Host "  NEXT: a short setup in ARMSTRONG itself: name your assistant, pick an AI model that fits" -ForegroundColor DarkGreen
Write-Host "  this computer (it downloads with a progress bar), and switch on any extras you want." -ForegroundColor DarkGreen
Write-Host ""
if ($Unattended) { exit 0 }
Read-Host "  Press Enter to start setup"
$env:PYTHONPATH = $dest; $env:PYTHONUTF8 = "1"
Set-Location $dest
& $vpy -m armstrong setup
if ($LASTEXITCODE -eq 3) {
    # setup finished: start ARMSTRONG itself as a new program (fresh keyboard input)
    try { $Host.UI.RawUI.WindowTitle = "ARMSTRONG" } catch {}
    & $vpy -m armstrong --launched
}
