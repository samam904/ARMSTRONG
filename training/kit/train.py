"""STEP 3 (small model) and STEP 4 (main model): teach the model from the examples, with LoRA through Unsloth.

    python train.py --role quick            the 0.8B (about 20-40 minutes)
    python train.py --role main             the 9B (about 3-5 hours)
    python train.py --role quick --smoke    a 2-minute check that training works on this PC (also times it)

It saves a checkpoint every so often: if it's stopped (or the PC restarts), running it again carries on.
The main model trains in 8-bit (fits 16 GB, close to full quality); if that runs out of memory it switches to 4-bit.
"""
import argparse
import json
import math
import os
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402  (work folder and caches first)
import render as RD  # noqa: E402


def base_dir(role, cfg):
    d = C.sub("models", "base", role)
    if not (d / "config.json").exists() or not list(d.glob("*.safetensors")):
        C.log(f"Downloading {cfg['base']} (the {'9B' if role == 'main' else '0.8B'} to train)...")
        C.hf_model(cfg["base"], d)
    return d


SMOKE = [
    {"messages": [{"role": "system", "content": "You are ARMSTRONG, a capable assistant running locally on the user's computer."},
                  {"role": "user", "content": "hey"}, {"role": "assistant", "content": "Hey! What are we doing today?"}]},
    {"messages": [{"role": "system", "content": "You are ARMSTRONG, a capable assistant running locally on the user's computer."},
                  {"role": "user", "content": "what's 12 times 11"}, {"role": "assistant", "content": "132."}]},
    {"messages": [{"role": "system", "content": "You are ARMSTRONG, a capable assistant running locally on the user's computer."},
                  {"role": "user", "content": "play beat it"},
                  {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {"name": "play_music", "arguments": {"query": "Beat It"}}}]},
                  {"role": "tool", "content": "Now playing Beat It by Michael Jackson."},
                  {"role": "assistant", "content": "Beat It is on."}],
     "tools": [{"type": "function", "function": {"name": "play_music", "description": "Play a song now.",
                "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}}]},
]


def examples(role, smoke):
    d = C.sub("data")
    f = d / f"{role}{'-smoke' if smoke else ''}-train.jsonl"
    if not f.exists() and smoke:
        f = d / f"{role}-train.jsonl"
    if not f.exists() and smoke:
        return (SMOKE * 30)[:80]                     # before STEP 2: a few built-in conversations are enough to check
    if not f.exists():
        raise SystemExit(f"No training examples yet ({f.name}). Run STEP 2 first.")
    rows = [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]
    if smoke:
        rows = (rows * 20)[:80]
    return rows


def is_oom(e):
    return "out of memory" in str(e).lower() or type(e).__name__ == "OutOfMemoryError"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=("main", "quick"), required=True)
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--load", choices=("16bit", "8bit", "4bit"), help="override how the model is loaded")
    a = ap.parse_args()
    cfg = C.config()[a.role]
    seed = C.config()["data"].get("seed", 7)
    C.keep_awake()
    C.free_gpu()

    import torch
    if not torch.cuda.is_available():
        raise SystemExit("PyTorch can't see your NVIDIA graphics card. Update the graphics driver, then run STEP 1 again.")
    name, total, free = C.gpu()
    C.log(f"Graphics card: {torch.cuda.get_device_name(0)} ({free:.1f} of {total:.1f} GB free)")
    if free and free < (12 if a.role == "main" else 4):
        C.log("Less graphics memory is free than this needs. Close games, browsers with video, and ARMSTRONG "
              "(or type 'engine unload' in it), then carry on.")
    _, advice = C.ram_advice(10)
    C.log(advice)

    bdir = base_dir(a.role, cfg)
    from unsloth import FastModel                       # before transformers, so Unsloth's speed-ups apply
    from transformers import Trainer, TrainingArguments, TrainerCallback

    mode = a.load or cfg.get("load", "16bit")
    max_len = int(cfg["max_seq_length"])

    def load(m):
        C.log(f"Loading {cfg['base']} in {m}...")
        return FastModel.from_pretrained(model_name=str(bdir), max_seq_length=max_len, load_in_4bit=(m == "4bit"),
                                         load_in_8bit=(m == "8bit"), full_finetuning=False, dtype=None)
    try:
        model, proc = load(mode)
    except Exception as e:
        if mode == "8bit" and (is_oom(e) or "8bit" in str(e).lower() or "8-bit" in str(e).lower()):
            C.log(f"8-bit didn't work here ({type(e).__name__}); using 4-bit instead.")
            torch.cuda.empty_cache()
            mode = "4bit"
            model, proc = load(mode)
        else:
            raise
    tok = getattr(proc, "tokenizer", proc)
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token

    model = FastModel.get_peft_model(model, finetune_vision_layers=False, finetune_language_layers=True,
                                     finetune_attention_modules=True, finetune_mlp_modules=True,
                                     r=int(cfg["lora_r"]), lora_alpha=int(cfg["lora_alpha"]), lora_dropout=0, bias="none",
                                     random_state=seed, use_gradient_checkpointing="unsloth")
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    C.log(f"Learning {trainable / 1e6:.0f} million settings on top of the model.")

    # ---------------------------------------------------------------- the examples, exactly as the model sees them
    tmpl = RD.compile_template(RD.template_text(bdir))
    rows, dropped = [], 0
    for ex in examples(a.role, a.smoke):
        r = RD.tokenize(tok, RD.render(tmpl, ex), max_len)
        if r:
            rows.append(r)
        else:
            dropped += 1
    if not rows:
        raise SystemExit("None of the examples fitted. Raise max_seq_length in config.json.")
    random.Random(seed).shuffle(rows)
    C.log(f"{len(rows)} examples to learn from" + (f" ({dropped} too long, left out)" if dropped else "") +
          f", {sum(len(r['input_ids']) for r in rows) / len(rows):.0f} tokens each on average.")

    class Rows(torch.utils.data.Dataset):
        def __len__(self):
            return len(rows)

        def __getitem__(self, i):
            return rows[i]

    def collate(batch):
        n = max(len(b["input_ids"]) for b in batch)
        pad = tok.pad_token_id
        return {"input_ids": torch.tensor([b["input_ids"] + [pad] * (n - len(b["input_ids"])) for b in batch]),
                "attention_mask": torch.tensor([b["attention_mask"] + [0] * (n - len(b["input_ids"])) for b in batch]),
                "labels": torch.tensor([b["labels"] + [-100] * (n - len(b["input_ids"])) for b in batch])}

    bs, ga = int(cfg["batch_size"]), int(cfg["grad_accum"])
    epochs = 1 if a.smoke else float(cfg["epochs"])
    steps_total = 30 if a.smoke else math.ceil(len(rows) / (bs * ga) * epochs)
    out = C.sub("checkpoints", a.role + ("-smoke" if a.smoke else ""))

    class Progress(TrainerCallback):
        t0 = None

        def on_step_end(self, args, state, control, **kw):
            if self.t0 is None:
                self.t0 = time.time()
                self.s0 = state.global_step
            done = state.global_step - self.s0
            if done and (done == 10 or state.global_step % 25 == 0):
                per = (time.time() - self.t0) / done
                left = (state.max_steps - state.global_step) * per
                loss = next((h["loss"] for h in reversed(state.log_history) if "loss" in h), None)
                C.log(f"   step {state.global_step}/{state.max_steps}" + (f", loss {loss:.3f}" if loss is not None else "") +
                      f", {per:.1f}s a step, about {C.hms(left)} left")

    args = TrainingArguments(
        output_dir=str(out), per_device_train_batch_size=bs, gradient_accumulation_steps=ga,
        num_train_epochs=epochs, max_steps=30 if a.smoke else -1, learning_rate=float(cfg["learning_rate"]),
        warmup_ratio=0.03, lr_scheduler_type="cosine", optim="adamw_8bit", weight_decay=0.01, bf16=True,
        logging_steps=5, save_steps=9999 if a.smoke else 100, save_total_limit=2, report_to="none", seed=seed,
        group_by_length=True, dataloader_num_workers=0, remove_unused_columns=False)
    trainer = Trainer(model=model, args=args, train_dataset=Rows(), data_collator=collate, callbacks=[Progress()])
    resume = any(out.glob("checkpoint-*")) and not a.smoke
    C.log(f"Training: about {steps_total} steps" + (" (carrying on from the last checkpoint)" if resume else "") + "...")
    t0 = time.time()
    try:
        trainer.train(resume_from_checkpoint=True if resume else None)
    except Exception as e:
        if is_oom(e):
            raise SystemExit("Ran out of graphics memory while training. In config.json lower max_seq_length for this "
                             "model (e.g. 4096), or set \"load\": \"4bit\", then run this step again (it carries on).")
        raise
    took = time.time() - t0
    tokens = sum(len(r["input_ids"]) for r in rows[: 30 * bs * ga]) if a.smoke else None
    if a.smoke:
        per_step = took / 30
        full = C.config()["data"]["main_examples" if a.role == "main" else "quick_examples"]
        C.log(f"Smoke test passed: {per_step:.1f}s a step ({tokens / took:.0f} tokens a second).")
        C.log(f"With {full} examples the full {a.role} training would take about "
              f"{C.hms(per_step * math.ceil(full * 0.96 / (bs * ga) * float(cfg['epochs'])))} on this PC.")
        return
    adapter = C.sub("output", f"{a.role}-adapter")
    model.save_pretrained(str(adapter))
    proc.save_pretrained(str(adapter))
    (adapter / "armstrong-train.json").write_text(json.dumps({"base": cfg["base"], "base_dir": str(bdir), "load": mode,
                                                              "examples": len(rows), "minutes": round(took / 60)}, indent=1))
    C.step_done(f"train-{a.role}", minutes=round(took / 60), load=mode)
    C.log(f"Done in {C.hms(took)}. Next: " + ("STEP 4 (train the main model)." if a.role == "quick" else "STEP 5 (convert and test)."))


if __name__ == "__main__":
    main()
