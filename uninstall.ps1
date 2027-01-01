# ARMSTRONG uninstaller: pick exactly what to remove.
# Started from "Uninstall ARMSTRONG.cmd" in the install folder, or from Windows Settings > Apps.
param([switch]$DryRun, [string[]]$Answers)
$ErrorActionPreference = "Continue"
$Host.UI.RawUI.WindowTitle = "Uninstall ARMSTRONG"

$dest = Split-Path -Parent $MyInvocation.MyCommand.Path
$data = Join-Path $env:APPDATA "ARMSTRONG"
$regKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ARMSTRONG"
$record = @{}
try { $r = Get-Content (Join-Path $dest "install-record.json") -Raw | ConvertFrom-Json; foreach ($p in $r.PSObject.Properties) { $record[$p.Name] = $p.Value } } catch {}
$answerIndex = 0
# this script only talks to Ollama on this PC: never through a proxy (VPN apps and antivirus web shields add one)
try { [System.Net.WebRequest]::DefaultWebProxy = New-Object System.Net.WebProxy } catch {}

function Read-Answer([string]$prompt) {
    if ($Answers) {
        $a = if ($script:answerIndex -lt $Answers.Count) { $Answers[$script:answerIndex] } else { "q" }
        $script:answerIndex++
        Write-Host "$prompt$a"
        return $a
    }
    return Read-Host $prompt
}
function Size([double]$b) {
    if ($b -ge 1GB) { return "{0:N1} GB" -f ($b / 1GB) }
    if ($b -ge 1MB) { return "{0:N0} MB" -f ($b / 1MB) }
    if ($b -gt 0) { return "{0:N0} KB" -f [math]::Max(1, $b / 1KB) }
    return ""
}
function Folder-Size([string]$p) {
    if (-not $p -or -not (Test-Path $p)) { return 0 }
    try { return [double]((Get-ChildItem -LiteralPath $p -Recurse -Force -File -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum) } catch { return 0 }
}
function Find-Uninstall([string]$like) {
    foreach ($root in @("HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*", "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*")) {
        $hit = Get-ItemProperty $root -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like $like } | Select-Object -First 1
        if ($hit) { return $hit }
    }
    return $null
}
function Ollama-Exe {
    $c = Get-Command ollama -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    foreach ($base in @($env:LOCALAPPDATA, $env:ProgramFiles)) {
        if (-not $base) { continue }
        $d = if ($base -eq $env:LOCALAPPDATA) { Join-Path $base "Programs\Ollama" } else { Join-Path $base "Ollama" }
        if (Test-Path (Join-Path $d "ollama.exe")) { return (Join-Path $d "ollama.exe") }
    }
    return $null
}
function Ollama-Models {
    # returns $null if Ollama can't be reached
    for ($i = 0; $i -lt 2; $i++) {
        try { return @((Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 4).models) } catch {}
        if ($i -eq 0) {
            $exe = Ollama-Exe
            if (-not $exe) { return $null }
            try { Start-Process $exe -ArgumentList "serve" -WindowStyle Hidden } catch { return $null }
            for ($w = 0; $w -lt 15; $w++) { Start-Sleep -Seconds 1; try { Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/version" -TimeoutSec 2 | Out-Null; break } catch {} }
        }
    }
    return $null
}

# ---------------------------------------------------------------- what's on this PC
Clear-Host
Write-Host ""
Write-Host "  ARMSTRONG UNINSTALLER" -ForegroundColor Green
Write-Host "  Looking at what's installed..." -ForegroundColor DarkGreen
$items = New-Object System.Collections.ArrayList
function Add-Item($kind, $label, $size, $note, $on, $extra) {
    [void]$items.Add([pscustomobject]@{ kind = $kind; label = $label; size = $size; note = $note; on = $on; extra = $extra })
}
if (Test-Path (Join-Path $dest "armstrong")) {
    Add-Item "program" "ARMSTRONG itself (program, shortcuts, Apps list entry)" (Folder-Size $dest) $dest $true $null
}
if (Test-Path $data) {
    Add-Item "data" "Your settings, memories and saved logins" (Folder-Size $data) "$data  (keep these to pick up where you left off if you reinstall)" $false $null
}
$models = Ollama-Models
$ollExe = Ollama-Exe
if ($models -ne $null) {
    foreach ($m in ($models | Sort-Object -Property size -Descending)) {
        $what = if ($m.name -like "nomic-embed-text*") { "memory smart recall helper" } else { "AI model" }
        Add-Item "model" "${what}: $($m.name)" ([double]$m.size) "" $false $m.name
    }
} else {
    $mdir = [Environment]::GetEnvironmentVariable("OLLAMA_MODELS", "User")
    if (-not $mdir) { $mdir = Join-Path $env:USERPROFILE ".ollama\models" }
    if (Test-Path $mdir) {
        Add-Item "modelsdir" "All AI model files (Ollama is off, so not listed one by one)" (Folder-Size $mdir) $mdir $false $mdir
    }
}
if ($ollExe) {
    $by = if ($record.ollama_by_armstrong) { "installed by ARMSTRONG" } else { "was here before ARMSTRONG" }
    Add-Item "ollama" "Ollama, the AI engine (other AI apps may use it too)" (Folder-Size (Split-Path $ollExe)) $by $false $null
}
if ($record.python_by_armstrong -and $record.python -and (Test-Path $record.python)) {
    Add-Item "python" "Python 3.12 (installed by ARMSTRONG; other programs may use it)" (Folder-Size (Split-Path $record.python)) (Split-Path $record.python) $false $record.python
}
if ($items.Count -eq 0) { Write-Host "  Nothing from ARMSTRONG was found on this PC." -ForegroundColor Green; if (-not $Answers) { Read-Host "  Press Enter to close" }; exit 0 }

# ---------------------------------------------------------------- pick
while ($true) {
    if (-not $Answers) { Clear-Host }
    Write-Host ""
    Write-Host "  ARMSTRONG UNINSTALLER" -ForegroundColor Green
    Write-Host "  Pick what to remove. Type a number to tick or untick it, then press Enter on its own to go." -ForegroundColor DarkGreen
    Write-Host ""
    $total = 0
    for ($i = 0; $i -lt $items.Count; $i++) {
        $it = $items[$i]
        $box = if ($it.on) { "[X]" } else { "[ ]" }
        if ($it.on) { $total += $it.size }
        Write-Host ("  {0} {1,2}  {2,-62} {3,8}" -f $box, ($i + 1), $it.label, (Size $it.size)) -ForegroundColor $(if ($it.on) { "Green" } else { "DarkGreen" })
        if ($it.note) { Write-Host ("            {0}" -f $it.note) -ForegroundColor DarkGray }
    }
    Write-Host ""
    Write-Host ("  Ticked: {0} will be freed.   A = tick everything   N = untick everything   Q = cancel" -f $(if ($total) { Size $total } else { "nothing" })) -ForegroundColor Green
    $a = (Read-Answer "  > ").Trim().ToLower()
    if ($a -eq "q") { Write-Host "  Cancelled. Nothing was removed." -ForegroundColor Green; if (-not $Answers) { Start-Sleep -Seconds 2 }; exit 0 }
    elseif ($a -eq "a") { foreach ($it in $items) { $it.on = $true } }
    elseif ($a -eq "n") { foreach ($it in $items) { $it.on = $false } }
    elseif ($a -eq "") {
        if (-not ($items | Where-Object { $_.on })) { Write-Host "  Nothing is ticked." -ForegroundColor Yellow; continue }
        break
    }
    else {
        foreach ($n in ($a -split "[ ,]+")) {
            $k = 0
            if ([int]::TryParse($n, [ref]$k) -and $k -ge 1 -and $k -le $items.Count) { $items[$k - 1].on = -not $items[$k - 1].on }
        }
    }
}

$picked = @($items | Where-Object { $_.on })
Write-Host ""
Write-Host "  This will remove:" -ForegroundColor Green
foreach ($it in $picked) { Write-Host ("   - {0}" -f $it.label) -ForegroundColor Green }
if ($picked | Where-Object { $_.kind -eq "data" }) { Write-Host "  Your settings and memories can't be brought back afterwards." -ForegroundColor Yellow }
$ok = (Read-Answer "  Type Y to go ahead, anything else to cancel: ").Trim().ToLower()
if ($ok -ne "y") { Write-Host "  Cancelled. Nothing was removed." -ForegroundColor Green; if (-not $Answers) { Start-Sleep -Seconds 2 }; exit 0 }

function Do-Step([string]$what, [scriptblock]$action) {
    Write-Host ("  [....] {0}" -f $what) -ForegroundColor Green
    if ($DryRun) { Write-Host "  [dry run] skipped" -ForegroundColor DarkGray; return }
    try { & $action; Write-Host ("  [ OK ] {0}" -f $what) -ForegroundColor Green }
    catch { Write-Host ("  [ !! ] {0}: {1}" -f $what, $_.Exception.Message) -ForegroundColor Yellow }
}

# ---------------------------------------------------------------- remove (models first: they need Ollama)
Write-Host ""
foreach ($it in ($picked | Where-Object { $_.kind -eq "model" })) {
    Do-Step "Removing $($it.extra)" {
        if ($ollExe) { & $ollExe rm $it.extra | Out-Null; if ($LASTEXITCODE -ne 0) { throw "ollama rm failed" } }
        else { Invoke-RestMethod -Method Delete -Uri "http://127.0.0.1:11434/api/delete" -Body (@{ model = $it.extra } | ConvertTo-Json) -ContentType "application/json" | Out-Null }
    }
}
if ($picked | Where-Object { $_.kind -eq "ollama" }) {
    Do-Step "Uninstalling Ollama" {
        Get-Process -Name "ollama*" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 1
        $u = Find-Uninstall "Ollama*"
        if (-not $u) { throw "Ollama's own uninstaller wasn't found: remove it from Settings > Apps" }
        $cmd = if ($u.QuietUninstallString) { $u.QuietUninstallString } else { "$($u.UninstallString) /VERYSILENT /SUPPRESSMSGBOXES /NORESTART" }
        Start-Process -FilePath "cmd.exe" -ArgumentList "/c", $cmd -Wait -WindowStyle Hidden
        if ($record.models_env_by_armstrong) { [Environment]::SetEnvironmentVariable("OLLAMA_MODELS", $null, "User") }
    }
}
foreach ($it in ($picked | Where-Object { $_.kind -eq "modelsdir" })) {
    Do-Step "Deleting AI model files in $($it.extra)" {
        Get-Process -Name "ollama*" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $it.extra -Recurse -Force
    }
}
if ($picked | Where-Object { $_.kind -eq "python" }) {
    Do-Step "Uninstalling Python 3.12" {
        $u = Find-Uninstall "Python 3.12*"
        if (-not $u) { throw "Python's uninstaller wasn't found: remove it from Settings > Apps" }
        $cmd = if ($u.QuietUninstallString) { $u.QuietUninstallString } else { "$($u.UninstallString) /quiet" }
        Start-Process -FilePath "cmd.exe" -ArgumentList "/c", $cmd -Wait -WindowStyle Hidden
    }
}
if ($picked | Where-Object { $_.kind -eq "data" }) {
    Do-Step "Deleting your settings, memories and saved logins" { Remove-Item -LiteralPath $data -Recurse -Force }
}
if ($picked | Where-Object { $_.kind -eq "program" }) {
    # the hotkey helper has no window: stop it quietly
    Get-Process -Name "pythonw" -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith((Join-Path $dest "venv"), [StringComparison]::OrdinalIgnoreCase) } |
        Stop-Process -Force -ErrorAction SilentlyContinue
    # ARMSTRONG must be closed first, or Windows won't let its files go
    $running = Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith((Join-Path $dest "venv"), [StringComparison]::OrdinalIgnoreCase) }
    if ($running -and -not $DryRun) {
        Write-Host "  ARMSTRONG is still open." -ForegroundColor Yellow
        $c = (Read-Answer "  Type Y to close it now (or close it yourself, then press Enter): ").Trim().ToLower()
        if ($c -eq "y") { $running | Stop-Process -Force -ErrorAction SilentlyContinue; Start-Sleep -Seconds 1 }
    }
    Do-Step "Removing shortcuts" {
        $desk = [Environment]::GetFolderPath("Desktop")
        $sm = [Environment]::GetFolderPath("StartMenu")
        $links = @()
        if ($desk) { $links += (Join-Path $desk "ARMSTRONG.lnk") }
        if ($sm) { $start = Join-Path $sm "Programs"; $links += (Join-Path $start "ARMSTRONG.lnk"); $links += (Join-Path $start "ARMSTRONG (safe mode).lnk") }
        $su = [Environment]::GetFolderPath("Startup")
        if ($su) { $links += (Join-Path $su "ARMSTRONG hotkey.lnk") }
        foreach ($f in $links) { Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue }
        Remove-Item -LiteralPath (Join-Path $env:LOCALAPPDATA "Microsoft\Windows Terminal\Fragments\ARMSTRONG") -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item -Path $regKey -Recurse -Force -ErrorAction SilentlyContinue
    }
    Do-Step "Removing the program folder" {
        Set-Location $env:TEMP
        Remove-Item -LiteralPath $dest -Recurse -Force -ErrorAction SilentlyContinue
        if (Test-Path $dest) {
            # a file still in use (often this window's own script): finish a moment after this window closes
            Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "timeout /t 2 >nul & rmdir /s /q `"$dest`"" -WindowStyle Hidden
        }
    }
}

$kept = @($items | Where-Object { -not $_.on })
Write-Host ""
Write-Host "  Done." -ForegroundColor Green
if ($kept.Count) {
    Write-Host "  Kept:" -ForegroundColor DarkGreen
    foreach ($it in $kept) { Write-Host ("   - {0}" -f $it.label) -ForegroundColor DarkGreen }
    if ($picked | Where-Object { $_.kind -eq "program" }) {
        if ($kept | Where-Object { $_.kind -eq "model" }) { Write-Host "  To remove an AI model later, open Terminal and type: ollama rm <model name>" -ForegroundColor DarkGreen }
        if ($kept | Where-Object { $_.kind -in @("ollama", "python") }) { Write-Host "  Ollama and Python can be removed later from Windows Settings > Apps." -ForegroundColor DarkGreen }
    } else {
        Write-Host "  Run this again any time (Settings > Apps > ARMSTRONG > Uninstall) to remove more." -ForegroundColor DarkGreen
    }
}
if (-not $Answers) { Read-Host "  Press Enter to close" | Out-Null }
