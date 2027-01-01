"""STEP 6: start using your trained models in ARMSTRONG.

The finished files are moved (or copied, if they're on another drive) into ARMSTRONG's own engine folder, so cleaning
up the training folder later can never delete the models you're using. ARMSTRONG switches to its own engine.

    python install.py              the newest main and small models
    python install.py --role main  just one of them
    python install.py --undo       go back to the models ARMSTRONG had before
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

C.use_armstrong()
from armstrong.core import store  # noqa: E402
from armstrong.services import brain  # noqa: E402


def newest(role):
    cfg = C.config()[role]
    files = sorted(C.sub("output").glob(f"armstrong-{role}-v*-{cfg['quant']}.gguf"), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=("main", "quick"))
    ap.add_argument("--undo", action="store_true")
    a = ap.parse_args()
    roles = [a.role] if a.role else ["quick", "main"]
    history = brain.brain_dir() / "previous-models.json"
    if a.undo:
        try:
            prev = json.loads(history.read_text())
        except (OSError, ValueError):
            raise SystemExit("There's nothing to go back to.")
        for role in roles:
            m = prev.get(role)
            if m and Path(m["path"]).exists():
                brain.set_model(role, m["path"], name=m.get("name", ""), source=m.get("source", ""))
                C.log(f"{role}: back to {m.get('name')}.")
        return
    prev = {}
    for role in roles:
        f = newest(role)
        if not f:
            C.log(f"No trained {role} model yet (STEP 5a makes it).")
            continue
        if brain.model(role):
            prev[role] = brain.model(role)
        dest = brain._sub("models") / f.name
        if not dest.exists():
            try:
                f.replace(dest)                          # same drive: instant
            except OSError:
                C.log(f"Copying {f.name} to {dest.parent}...")
                shutil.copy2(f, dest)                    # another drive
        name = f"{C.config()[role]['name']} v{f.name.split('-v')[1].split('-')[0]}"
        brain.set_model(role, dest, name=name, source="trained")
        C.log(f"{role}: ARMSTRONG now uses {name} ({dest}).")
    if prev:
        history.write_text(json.dumps(prev, indent=1))
    if not brain.runtime():
        C.llama_tool("llama-server")
    store.save({"engine": "native"})
    C.log("Done. Open ARMSTRONG (or type 'engine' in it to see the models). If you preferred the old ones: "
          "python install.py --undo")
    C.step_done("install", **{r: str(brain.model(r)["path"]) for r in roles if brain.model(r)})


if __name__ == "__main__":
    main()
