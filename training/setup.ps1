# STEP 1 of ARMSTRONG's model training kit: set up everything it needs (about 1-2 hours, mostly downloading).
# Everything big goes in one folder you choose (D: by default when you have it). Nothing big lands on C:.
$ErrorActionPreference = "Continue"      # programs report problems by their exit code; those are checked one by one
$Kit = $PSScriptRoot
function Say($t, $c = "Green") { Write-Host $t -ForegroundColor $c }
function Fail($t) { Write-Host ""; Write-Host $t -ForegroundColor Red; Write-Host ""; Read-Host "Press Enter to close"; exit 1 }

Say "ARMSTRONG model training kit - STEP 1: set up" "Cyan"
Say "-----------------------------------------------" "Cyan"

# ---------------------------------------------------------------- where to work
$wdFile = Join-Path $Kit "work-dir.txt"
$previous = if (Test-Path $wdFile) { (Get-Content $wdFile -Raw).Trim() } else { "" }
$suggest = if ($previous) { $previous } elseif (Test-Path "D:\") { "D:\ARMSTRONG-training" } else { "$env:LOCALAPPDATA\ARMSTRONG\training" }
Write-Host ""
Write-Host "Where should training keep its files? It needs about 100 GB free at its busiest."
$ans = Read-Host "Folder [$suggest]"
$Work = if ($ans.Trim()) { $ans.Trim().Trim('"') } else { $suggest }
try { New-Item -ItemType Directory -Force -Path $Work -ErrorAction Stop | Out-Null } catch { Fail "Can't use $Work : $($_.Exception.Message)" }
$Work = (Resolve-Path $Work).Path
$drive = (Get-Item $Work).PSDrive
$freeGB = [math]::Round($drive.Free / 1GB)
Say "Using $Work ($freeGB GB free on $($drive.Name):)"
if ($freeGB -lt 100) {
    Say "That's less than the 100 GB the busiest step needs." "Yellow"
    if ((Read-Host "Carry on anyway? (y/n)") -ne "y") { exit 1 }
}
[System.IO.File]::WriteAllText($wdFile, $Work)          # the kit reads the work folder from here

# every cache and temp folder goes in the work folder too (pip, PyTorch and Hugging Face default to C:)
$Cache = Join-Path $Work "cache"
foreach ($d in "pip", "huggingface", "torch", "triton", "tmp") { New-Item -ItemType Directory -Force -Path (Join-Path $Cache $d) | Out-Null }
$env:PIP_CACHE_DIR = Join-Path $Cache "pip"
$env:HF_HOME = Join-Path $Cache "huggingface"
$env:TORCH_HOME = Join-Path $Cache "torch"
$env:TRITON_CACHE_DIR = Join-Path $Cache "triton"
$env:TMP = Join-Path $Cache "tmp"
$env:TEMP = $env:TMP
$env:HF_HUB_DISABLE_TELEMETRY = "1"

# ---------------------------------------------------------------- the graphics card
$gpu = $null
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) { $gpu = & nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader }
if (-not $gpu) { Fail "No NVIDIA graphics card was found (nvidia-smi didn't answer). Install or update the NVIDIA driver first." }
Say "Graphics card: $gpu"

# ---------------------------------------------------------------- Python
$py = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    foreach ($v in "3.12", "3.13", "3.11") {
        $p = & py "-$v" -c "import sys; print(sys.executable)" 2>&1 | Out-String
        if ($LASTEXITCODE -eq 0 -and $p.Trim()) { $py = @("py", "-$v"); break }
    }
}
if (-not $py) {
    Say "Python 3.12 isn't installed. It's needed for training (ARMSTRONG itself doesn't change)." "Yellow"
    if ((Read-Host "Install Python 3.12 now with winget? (y/n)") -eq "y") {
        winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
        $py = @("py", "-3.12")
    } else { Fail "Install Python 3.12 from python.org, then run this step again." }
}
$Venv = Join-Path $Work "venv"
$Python = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $Python)) {
    Say "Making a separate Python for training in $Venv ..."
    & $py[0] $py[1] -m venv $Venv
    if ($LASTEXITCODE -ne 0) { Fail "Couldn't create the training Python." }
}
[System.IO.File]::WriteAllText((Join-Path $Kit "venv-path.txt"), $Python)    # the STEP files find the training Python here
& $Python -m pip install --upgrade pip --quiet

# ---------------------------------------------------------------- PyTorch for NVIDIA (the CUDA build), then the rest
$torchIndex = "https://download.pytorch.org/whl/cu128"
Say "Installing PyTorch for your graphics card (about 3 GB)..."
& $Python -m pip install torch torchvision --index-url $torchIndex
if ($LASTEXITCODE -ne 0) { Fail "PyTorch didn't install. Check your internet connection and run this step again." }
Say "Installing Unsloth and the other training tools..."
& $Python -m pip install -r (Join-Path $Kit "kit\requirements.txt") --extra-index-url $torchIndex
if ($LASTEXITCODE -ne 0) { Fail "The training tools didn't install. Run this step again (it carries on); if it keeps failing, see 'If something goes wrong' in the guide." }
# some packages pull in the CPU-only PyTorch from the normal index: put the graphics-card one back if so
$cuda = (& $Python -c "import torch; print(torch.cuda.is_available())" 2>&1 | Out-String).Trim().Split("`n")[-1].Trim()
if ($cuda -ne "True") {
    Say "Putting the graphics-card version of PyTorch back..." "Yellow"
    & $Python -m pip install --force-reinstall --no-deps torch torchvision --index-url $torchIndex
    $cuda = (& $Python -c "import torch; print(torch.cuda.is_available())" 2>&1 | Out-String).Trim().Split("`n")[-1].Trim()
    if ($cuda -ne "True") { Fail "PyTorch still can't use the graphics card. Update the NVIDIA driver (it needs CUDA 12.8 support, any 2025+ driver), restart, and run this step again." }
}

# ---------------------------------------------------------------- models to train, llama.cpp, and a quick real test
& $Python (Join-Path $Kit "kit\prepare.py")
if ($LASTEXITCODE -ne 0) { Fail "Setup stopped (see the message above). Run this step again to carry on." }
Say ""
Say "Checking that training really works on this PC (about 2-5 minutes, the first run compiles some things)..."
& $Python (Join-Path $Kit "kit\train.py") --role quick --smoke
if ($LASTEXITCODE -ne 0) { Fail "The training test failed (see above). The guide's 'If something goes wrong' section covers the usual causes." }
Say ""
Say "STEP 1 is done. Next: STEP 2 (the teacher writes the training data, overnight)." "Cyan"
Read-Host "Press Enter to close"
