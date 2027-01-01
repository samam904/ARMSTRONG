"""STEP 7: free the space training used. ARMSTRONG's own models (in its engine folder) are never touched.

    python cleanup.py                 asks which choice you want
    python cleanup.py --models-only   keep nothing but what ARMSTRONG uses (about 7 GB, in ARMSTRONG's engine folder)
    python cleanup.py --keep-data     also keep the training examples and learnt adapters (about 1-2 GB more)
    python cleanup.py --keep-all      only remove temporary files

Runs with ARMSTRONG's own Python, so it can also remove the training software.
"""
import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402


def size_gb(p):
    if not p.exists():
        return 0
    if p.is_file():
        return p.stat().st_size / 1e9
    total = 0
    for f in p.rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            pass
    return total / 1e9


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--models-only", action="store_true")
    g.add_argument("--keep-data", action="store_true")
    g.add_argument("--keep-all", action="store_true")
    ap.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    a = ap.parse_args()
    w = C.work_dir()
    C.use_armstrong()
    from armstrong.services import brain
    using = [Path(brain.model(r)["path"]).resolve() for r in ("quick", "main") if brain.model(r)]
    if any(w.resolve() in p.parents for p in using):
        raise SystemExit("ARMSTRONG is using a model inside the training folder. Run STEP 6 first (it moves the models "
                         "into ARMSTRONG's engine folder), then clean up.")
    parts = {"temporary files": [w / "work", w / "cache", w / "llama.cpp-src", w / "checkpoints"],
             "teacher model": [w / "models" / "teacher"],
             "base models for training": [w / "models" / "base"],
             "training software": [w / "venv"],
             "training examples, reports and learnt adapters": [w / "data", w / "reports", w / "output"]}
    choice = "models" if a.models_only else "data" if a.keep_data else "all" if a.keep_all else None
    print(f"Training folder: {w}")
    for name, paths in parts.items():
        print(f"   {name:<48} {sum(size_gb(p) for p in paths):6.1f} GB")
    print(f"ARMSTRONG's own models are kept either way: {', '.join(str(p) for p in using) or '(none installed yet)'}")
    if not choice:
        print("\n1. Keep only what ARMSTRONG uses (delete everything above)\n"
              "2. Keep the training examples too, so retraining skips the overnight step (recommended)\n"
              "3. Only remove temporary files\n")
        choice = {"1": "models", "2": "data", "3": "all"}.get(input("Choose 1, 2 or 3 (anything else cancels): ").strip())
        if not choice:
            return print("Nothing was deleted.")
    remove = list(parts["temporary files"])
    if choice in ("models", "data"):
        remove += parts["teacher model"] + parts["base models for training"] + parts["training software"]
    if choice == "models":
        remove += parts["training examples, reports and learnt adapters"]
    total = sum(size_gb(p) for p in remove)
    if not a.yes and input(f"Delete {total:.1f} GB? (y/n) ").strip().lower() != "y":
        return print("Nothing was deleted.")
    for p in remove:
        if p.exists():
            shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink()
    left = [p for p in remove if p.exists()]
    print(f"Freed about {total - sum(size_gb(p) for p in left):.1f} GB." +
          (" Some files were in use and stayed: close other windows and run this again." if left else ""))
    if choice == "models":
        C.log("To train again later, run STEP 1 and STEP 2 again.")
    elif choice == "data":
        C.log("To train again later, run STEP 1 (downloads the software and models again), then STEP 3.")


if __name__ == "__main__":
    main()
