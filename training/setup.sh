#!/usr/bin/env bash
# STEP 1 on Linux or WSL (plan B if the Windows training tools give trouble). Same as setup.ps1.
# In WSL, put the work folder on D: as /mnt/d/ARMSTRONG-training (slower disk access, but it keeps C: free).
set -e
KIT="$(cd "$(dirname "$0")" && pwd)"
prev=""; [ -f "$KIT/work-dir.txt" ] && prev="$(cat "$KIT/work-dir.txt")"
suggest="${prev:-$( [ -d /mnt/d ] && echo /mnt/d/ARMSTRONG-training || echo "$HOME/ARMSTRONG-training")}"
read -r -p "Where should training keep its files (about 100 GB)? [$suggest] " WORK
WORK="${WORK:-$suggest}"; mkdir -p "$WORK"; printf '%s' "$WORK" > "$KIT/work-dir.txt"
echo "Using $WORK ($(df -BG --output=avail "$WORK" | tail -1 | tr -d ' ') free)"
export PIP_CACHE_DIR="$WORK/cache/pip" HF_HOME="$WORK/cache/huggingface" TORCH_HOME="$WORK/cache/torch" TMPDIR="$WORK/cache/tmp" HF_HUB_DISABLE_TELEMETRY=1
mkdir -p "$PIP_CACHE_DIR" "$HF_HOME" "$TORCH_HOME" "$TMPDIR"
command -v nvidia-smi >/dev/null || { echo "No NVIDIA card visible (in WSL, install the Windows NVIDIA driver; nothing is needed inside WSL)."; exit 1; }
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader
PYBIN="$(command -v python3.12 || command -v python3)"
[ -x "$WORK/venv/bin/python" ] || "$PYBIN" -m venv "$WORK/venv"
PY="$WORK/venv/bin/python"; printf '%s' "$PY" > "$KIT/venv-path.txt"
"$PY" -m pip install --upgrade pip -q
"$PY" -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
"$PY" -m pip install -r "$KIT/kit/requirements.txt" --extra-index-url https://download.pytorch.org/whl/cu128
"$PY" -c "import torch; assert torch.cuda.is_available(), 'PyTorch cannot see the GPU'"
# ARMSTRONG: set ARMSTRONG_APP_DIR to your ARMSTRONG folder if it isn't found by itself
"$PY" "$KIT/kit/prepare.py"
"$PY" "$KIT/kit/train.py" --role quick --smoke
echo "STEP 1 is done. Next: $PY $KIT/kit/make_data.py  (or $PY $KIT/kit/run_all.py for steps 2-6)"
