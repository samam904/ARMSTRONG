"""Part of STEP 1: check this PC, fetch the two models to train and make sure llama.cpp is ready."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402


def main():
    w = C.work_dir()
    free_disk = C.disk_free_gb(w)
    ram, total = C.free_ram_gb()
    name, vram, vfree = C.gpu()
    C.log(f"Work folder: {w} ({free_disk:.0f} GB free)")
    C.log(f"Memory: {ram:.1f} of {total:.0f} GB free.  Graphics card: {name or 'none found'} ({vram:.0f} GB)")
    if not name:
        raise SystemExit("No NVIDIA graphics card was found (nvidia-smi didn't answer). Training needs one.")
    if free_disk < 60:
        C.log("Warning: less than 60 GB free here. The whole process needs about 100 GB at its peak.")
    import torch
    if not torch.cuda.is_available():
        raise SystemExit("PyTorch can't use the graphics card. Update the NVIDIA driver and run STEP 1 again.")
    C.log(f"PyTorch {torch.__version__} can use {torch.cuda.get_device_name(0)}.")
    exe = C.llama_tool("llama-server")
    C.log(f"llama.cpp: {exe.parent}")
    for role in ("quick", "main"):
        cfg = C.config()[role]
        d = C.sub("models", "base", role)
        if (d / "config.json").exists() and list(d.glob("*.safetensors")):
            C.log(f"{cfg['base']}: already here.")
            continue
        C.log(f"Downloading {cfg['base']} ({'about 19 GB' if role == 'main' else 'about 2 GB'})...")
        C.hf_model(cfg["base"], d)
    C.step_done("setup")
    C.log("Ready.")


if __name__ == "__main__":
    main()
