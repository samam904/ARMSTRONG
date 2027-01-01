"""STEP 5a: turn the trained models into the files ARMSTRONG runs (GGUF), small and fast.

  1. merge what was learnt (the LoRA) into the original 16-bit weights, one file at a time (light on memory); every
     other part of the model, including the 9B's guess-ahead (MTP) layer, is kept exactly as it was
  2. convert to GGUF with llama.cpp's own converter (the version that matches ARMSTRONG's engine)
  3. shrink: 9B to Q4_K_M, calibrated on ARMSTRONG-style text (importance matrix); 0.8B to Q8_0
  4. delete the big in-between files once the small ones check out

    python export.py --role quick
    python export.py --role main
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import render as RD  # noqa: E402


# ------------------------------------------------------------------------------------------------ 1. merge
def lora_pairs(adapter_dir):
    """{base weight name: (A, B)} from a PEFT adapter, plus its scale."""
    from safetensors.torch import load_file
    conf = json.loads((Path(adapter_dir) / "adapter_config.json").read_text())
    r, alpha = int(conf["r"]), float(conf.get("lora_alpha", conf["r"]))
    scale = alpha / (r ** 0.5) if conf.get("use_rslora") else alpha / r
    f = Path(adapter_dir) / "adapter_model.safetensors"
    w = load_file(str(f))
    pairs = {}
    for k, v in w.items():
        m = re.match(r"^(?:base_model\.model\.)?(.+)\.lora_([AB])(?:\.default)?\.weight$", k)
        if m:
            pairs.setdefault(m.group(1), {})[m.group(2)] = v
    return {mod: (p["A"], p["B"]) for mod, p in pairs.items() if "A" in p and "B" in p}, scale


def _match(module, names):
    """The base model's weight for a LoRA module (names can differ by a 'model.' prefix between libraries)."""
    cands = [module + ".weight"]
    parts = module.split(".")
    for i in range(1, min(4, len(parts))):
        cands.append(".".join(parts[i:]) + ".weight")
    for c in list(cands):
        cands += ["model." + c, c.replace("model.language_model.", "model.language_model.model.")]
    for c in cands:
        if c in names:
            return c
    tail = ".".join(parts[-5:]) + ".weight"              # last resort: a unique name ending the same way
    hits = [n for n in names if n.endswith(tail)]
    return hits[0] if len(hits) == 1 else None


def merge(base, adapter, out, log=C.log):
    """Write base + learnt changes to `out`, shard by shard. Returns how many weights changed."""
    import torch
    from safetensors import safe_open
    from safetensors.torch import save_file
    base, out = Path(base), Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    pairs, scale = lora_pairs(adapter)
    idx_file = base / "model.safetensors.index.json"
    if idx_file.exists():
        weight_map = json.loads(idx_file.read_text())["weight_map"]
    else:
        only = next(base.glob("*.safetensors"))
        with safe_open(str(only), "pt") as f:
            weight_map = {k: only.name for k in f.keys()}
    target = {}
    for mod in pairs:
        name = _match(mod, weight_map)
        if not name:
            raise RuntimeError(f"couldn't find the base weight for {mod}")
        target[name] = mod
    changed = 0
    for shard in sorted(set(weight_map.values())):
        tensors = {}
        with safe_open(str(base / shard), "pt") as f:
            meta = f.metadata()
            for k in f.keys():
                t = f.get_tensor(k)
                if k in target:
                    A, B = pairs[target[k]]
                    delta = (B.float() @ A.float()) * scale
                    if delta.shape != t.shape:
                        raise RuntimeError(f"shape mismatch for {k}: {tuple(delta.shape)} vs {tuple(t.shape)}")
                    t = (t.float() + delta).to(t.dtype)
                    changed += 1
                tensors[k] = t.contiguous()
        save_file(tensors, str(out / shard), metadata=meta or {"format": "pt"})
        log(f"   merged {shard}")
        del tensors
    if changed != len(target):
        raise RuntimeError(f"only {changed} of {len(target)} learnt weights were applied")
    for f in base.iterdir():                             # config, tokenizer, chat template, index: unchanged
        if f.is_file() and not f.name.endswith(".safetensors"):
            shutil.copy2(f, out / f.name)
    return changed


def carry_over(base, merged, log=C.log):
    """After a merge by another tool: put back anything it dropped (the guess-ahead 'mtp.*' weights, which training
    libraries often leave out) and the original model settings, so llama.cpp exports the full model."""
    from safetensors import safe_open
    from safetensors.torch import save_file
    base, merged = Path(base), Path(merged)

    def weight_map(d):
        idx = d / "model.safetensors.index.json"
        if idx.exists():
            return json.loads(idx.read_text())["weight_map"]
        out = {}
        for sh in d.glob("*.safetensors"):
            with safe_open(str(sh), "pt") as f:
                out.update({k: sh.name for k in f.keys()})
        return out
    bmap, mmap = weight_map(base), weight_map(merged)
    missing = [k for k in bmap if k not in mmap and (k.startswith("mtp.") or ".mtp." in k or k.startswith("model.mtp."))]
    if missing:
        tensors = {}
        for sh in sorted({bmap[k] for k in missing}):
            with safe_open(str(base / sh), "pt") as f:
                tensors.update({k: f.get_tensor(k).contiguous() for k in missing if bmap[k] == sh})
        save_file(tensors, str(merged / "model-mtp.safetensors"), metadata={"format": "pt"})
        mmap.update({k: "model-mtp.safetensors" for k in missing})
        (merged / "model.safetensors.index.json").write_text(json.dumps({"metadata": {}, "weight_map": mmap}, indent=1))
        log(f"   put back {len(missing)} guess-ahead weights the merge left out")
    for name in ("config.json", "generation_config.json", "chat_template.jinja", "tokenizer_config.json", "tokenizer.json",
                 "preprocessor_config.json", "processor_config.json", "video_preprocessor_config.json"):
        if (base / name).exists():
            shutil.copy2(base / name, merged / name)
    return len(missing)


def unsloth_merge(adapter, out):
    """Plan B: Unsloth's own merge (it re-reads the original 16-bit weights, so 4-bit loading is fine here)."""
    from unsloth import FastModel
    model, proc = FastModel.from_pretrained(str(adapter), load_in_4bit=True)
    if Path(out).exists():
        shutil.rmtree(out)
    model.save_pretrained_merged(str(out), proc, save_method="merged_16bit")


# ------------------------------------------------------------------------------------------------ 2. convert
def llama_source():
    """llama.cpp's converter, from the same release as ARMSTRONG's engine (so new models like Qwen3.5 convert right)."""
    C.use_armstrong()
    from armstrong.services import brain
    rt = brain.runtime()
    tag = (rt or {}).get("tag") or "master"
    d = C.sub("llama.cpp-src") / tag
    conv = next(d.glob("*/convert_hf_to_gguf.py"), None) if d.exists() else None
    if conv:
        return conv
    url = f"https://github.com/ggml-org/llama.cpp/archive/refs/{'tags/' + tag if tag != 'master' else 'heads/master'}.zip"
    C.log(f"Getting llama.cpp's converter ({tag})...")
    z = d.with_suffix(".zip")
    with urllib.request.urlopen(url, timeout=120) as r, open(z, "wb") as f:
        shutil.copyfileobj(r, f)
    with zipfile.ZipFile(z) as zf:
        for n in zf.namelist():
            if ".." in Path(n).parts:
                raise RuntimeError("unsafe path in the llama.cpp source")
        keep = [n for n in zf.namelist() if n.split("/", 1)[-1].startswith(("convert_hf_to_gguf", "gguf-py/", "conversion/"))
                or n.endswith("/requirements.txt")]
        zf.extractall(d, keep)
    z.unlink()
    return next(d.glob("*/convert_hf_to_gguf.py"))


def convert(model_dir, out_file):
    conv = llama_source()
    env = dict(__import__("os").environ, PYTHONPATH=str(conv.parent / "gguf-py"))
    cmd = [sys.executable, str(conv), str(model_dir), "--outtype", "bf16", "--outfile", str(out_file)]
    C.log("Converting to GGUF (a few minutes)...")
    r = subprocess.run(cmd, env=env, cwd=str(conv.parent), capture_output=True, text=True)
    if r.returncode != 0 or not Path(out_file).exists():
        raise SystemExit("llama.cpp's converter failed:\n" + (r.stderr or r.stdout)[-3000:])


# ------------------------------------------------------------------------------------------------ 3. shrink
def calibration_text(role, tmpl, n=250):
    f = C.sub("data") / f"{role}-train.jsonl"
    rows = [json.loads(l) for l in open(f, encoding="utf-8")][:n] if f.exists() else []
    text = "\n\n".join(RD.render(tmpl, r) for r in rows)
    p = C.sub("work") / f"calibration-{role}.txt"
    p.write_text(text or "Hello! How can I help you today?", encoding="utf-8")
    return p


def run(exe, args, what):
    C.log(what)
    r = subprocess.run([str(exe)] + [str(a) for a in args], capture_output=True, text=True, cwd=str(Path(exe).parent))
    if r.returncode != 0:
        raise SystemExit(f"{Path(exe).name} failed:\n" + (r.stderr or r.stdout)[-3000:])
    return r.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=("main", "quick"), required=True)
    ap.add_argument("--keep", action="store_true", help="keep the big in-between files")
    ap.add_argument("--no-imatrix", action="store_true")
    a = ap.parse_args()
    cfg = C.config()[a.role]
    adapter = C.work_dir() / "output" / f"{a.role}-adapter"
    C.keep_awake()
    C.free_gpu()
    info = json.loads((adapter / "armstrong-train.json").read_text()) if (adapter / "armstrong-train.json").exists() else None
    if not info:
        raise SystemExit(f"The {a.role} model hasn't been trained yet (STEP {'3' if a.role == 'quick' else '4'}).")
    base = Path(info["base_dir"])
    merged = C.sub("work", f"{a.role}-merged")
    C.log(f"Merging what was learnt into {cfg['base']}...")
    try:
        n = merge(base, adapter, merged)
        C.log(f"   {n} weights updated; everything else kept as it was.")
    except RuntimeError as e:
        C.log(f"   The direct merge didn't fit this adapter ({e}); using Unsloth's merge instead...")
        unsloth_merge(adapter, merged)
        carry_over(base, merged)
    version = 1 + len(list(C.sub("output").glob(f"armstrong-{a.role}-v*-{cfg['quant']}.gguf")))
    stem = f"armstrong-{a.role}-v{version}"
    bf16 = C.sub("work") / f"{stem}-bf16.gguf"
    convert(merged, bf16)
    final = C.sub("output") / f"{stem}-{cfg['quant']}.gguf"
    quant = C.llama_tool("llama-quantize")
    args = []
    if a.role == "main" and not a.no_imatrix:
        tmpl = RD.compile_template(RD.template_text(base))
        calib = calibration_text(a.role, tmpl)
        imat = C.sub("work") / f"{stem}-imatrix.gguf"
        run(C.llama_tool("llama-imatrix"), ["-m", bf16, "-f", calib, "-o", imat, "-c", "512", "--chunks", "150", "-ngl", "auto"],
            "Calibrating the shrink on ARMSTRONG-style text (10-20 minutes)...")
        args = ["--imatrix", imat]
    run(quant, args + [bf16, final, cfg["quant"]], f"Shrinking to {cfg['quant']}...")
    C.use_armstrong()
    from armstrong.services import brain
    d = brain.describe_model(final)
    size = final.stat().st_size / 1e9
    C.log(f"Made {final.name} ({size:.1f} GB, {d['arch']}" + (", guess-ahead kept" if d["mtp"] else "") + ").")
    if a.role == "main" and not d["mtp"]:
        C.log("   (No guess-ahead layer in this file, so the speed boost won't apply. Replies are still quick.)")
    if not a.keep:
        shutil.rmtree(merged, ignore_errors=True)
        for f in C.sub("work").glob(f"{stem}-*"):
            f.unlink()
        C.log("Removed the big in-between files.")
    C.step_done(f"export-{a.role}", file=str(final), gb=round(size, 1), mtp=d["mtp"])
    C.log("Next: STEP 5b (test it), or STEP 6 to start using it.")


if __name__ == "__main__":
    main()
