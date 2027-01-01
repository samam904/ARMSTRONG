"""Steps 2 to 6 one after another (after STEP 1). Finished steps are skipped, so running it again after a stop or a
restart carries on where it was. Stops at the first problem with the message that explains it."""
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

KIT = Path(__file__).resolve().parent
STEPS = [("data", "STEP 2: the teacher writes the training data (5-10 hours)", ["make_data.py"]),
         ("train-quick", "STEP 3: train the small model (20-40 minutes)", ["train.py", "--role", "quick"]),
         ("train-main", "STEP 4: train the main model (3-5 hours)", ["train.py", "--role", "main"]),
         ("export-quick", "STEP 5: convert the small model", ["export.py", "--role", "quick"]),
         ("export-main", "STEP 5: convert the main model (up to an hour)", ["export.py", "--role", "main"]),
         ("eval-quick", "STEP 5: test the small model", ["evaluate.py", "--role", "quick"]),
         ("eval-main", "STEP 5: test the main model, including the search exam", ["evaluate.py", "--role", "main"]),
         ("install", "STEP 6: start using them in ARMSTRONG", ["install.py"])]


def main():
    if not C.done("setup"):
        raise SystemExit("Run STEP 1 (set up) first.")
    C.keep_awake()
    t0 = time.time()
    for key, title, cmd in STEPS:
        if C.done(key):
            C.log(f"{title}: already done, skipping.")
            continue
        C.log("=" * 70)
        C.log(title)
        C.log("=" * 70)
        r = subprocess.run([sys.executable, str(KIT / cmd[0])] + cmd[1:])
        if r.returncode != 0:
            raise SystemExit(f"\n{title} stopped (see above). Fix what it says and run RUN ALL again: finished steps are skipped.")
    C.log(f"All done in {C.hms(time.time() - t0)}. ARMSTRONG is now using your own models. The test reports are in "
          f"{C.sub('reports')}. When you're happy, run STEP 7 to free the space.")


if __name__ == "__main__":
    main()
