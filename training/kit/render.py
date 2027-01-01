"""Turns a training conversation into the exact text the model sees, using the model's own chat template (the same one
llama.cpp uses when ARMSTRONG runs it), and marks which parts the model should learn to write (its own replies)."""
import json
from pathlib import Path


def template_text(model_dir):
    """The chat template that ships with the model."""
    d = Path(model_dir)
    if (d / "chat_template.jinja").exists():
        return (d / "chat_template.jinja").read_text(encoding="utf-8")
    for name in ("tokenizer_config.json", "chat_template.json", "processor_config.json"):
        p = d / name
        if p.exists():
            t = json.loads(p.read_text(encoding="utf-8")).get("chat_template")
            if isinstance(t, list):                     # several named templates: the default one
                t = next((x["template"] for x in t if x.get("name") == "default"), t[0]["template"])
            if t:
                return t
    raise FileNotFoundError(f"no chat template in {d}")


def compile_template(text):
    """Set up like Hugging Face's apply_chat_template (trimmed blocks, loop controls, tojson)."""
    import jinja2
    from jinja2.sandbox import ImmutableSandboxedEnvironment

    def raise_exception(msg):
        raise jinja2.exceptions.TemplateError(msg)

    env = ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True, extensions=["jinja2.ext.loopcontrols"])
    env.filters["tojson"] = lambda x, indent=None, separators=None, sort_keys=False, ensure_ascii=False: \
        json.dumps(x, indent=indent, separators=separators, sort_keys=sort_keys, ensure_ascii=ensure_ascii)
    env.globals["raise_exception"] = raise_exception
    return env.from_string(text)


def render(tmpl, example, add_generation_prompt=False, enable_thinking=None):
    msgs = example["messages"]
    think = example.get("thinking", False) if enable_thinking is None else enable_thinking
    return tmpl.render(messages=msgs, tools=example.get("tools") or None, add_generation_prompt=add_generation_prompt,
                       enable_thinking=think, add_vision_id=False)


START, END = "<|im_start|>assistant\n", "<|im_end|>"


def learn_spans(text):
    """Character ranges of the model's own replies (after '<|im_start|>assistant\\n', up to and including '<|im_end|>')."""
    spans, i = [], 0
    while True:
        a = text.find(START, i)
        if a < 0:
            return spans
        b = text.find(END, a + len(START))
        if b < 0:
            spans.append((a + len(START), len(text)))
            return spans
        spans.append((a + len(START), b + len(END)))
        i = b + len(END)


def tokenize(tok, text, max_len):
    """input_ids and labels (-100 = don't learn this token) for one conversation, or None if it's too long."""
    enc = tok(text, add_special_tokens=False, return_offsets_mapping=True)
    ids, offsets = enc["input_ids"], enc["offset_mapping"]
    if len(ids) > max_len:
        return None
    spans = learn_spans(text)
    labels = []
    for tid, (s, e) in zip(ids, offsets):
        learn = any(a <= s < b for a, b in spans) if e > s else False
        labels.append(tid if learn else -100)
    if all(l == -100 for l in labels):
        return None
    return {"input_ids": ids, "labels": labels, "attention_mask": [1] * len(ids)}
