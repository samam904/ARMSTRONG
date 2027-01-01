"""Pictures from a local Stable Diffusion server (Forge / AUTOMATIC1111 / SD.Next started with --api).
What it draws is decided by the model you load in that server. The one thing refused here: sexual content involving minors."""
import base64
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from armstrong.core import platform as P
from armstrong.core import store

_MINOR = re.compile(r"\b(child|children|kid|kids|minor|minors|underage|under-age|loli|lolita|shota|toddler|toddlers|preteen|pre-teen|infant|schoolchild|elementary school|middle school|junior high)\b"
                    r"|\b(?:[1-9]|1[0-7])[- ]?(?:yo|y/o|year[- ]?olds?|years?[- ]old)\b", re.I)
_SEXUAL = re.compile(r"\b(nsfw|nude|nudes|naked|topless|sex|sexual|porn|porno|erotic|explicit|lewd|hentai|fetish|genitals|nipples|undressed|lingerie)\b", re.I)


def generate(prompt, negative="", width=0, height=0):
    if _MINOR.search(prompt) and _SEXUAL.search(prompt):
        return "I won't make that image."
    cfg = store.get("imagegen", {})
    folder = Path(store.get("imagegen.folder", "") or (Path.home() / "Pictures" / "ARMSTRONG"))
    folder.mkdir(parents=True, exist_ok=True)
    from armstrong.services import brain
    if cfg.get("free_vram", True) and brain.active():
        brain.stop("main")                # the picture gets the graphics memory; the main model reloads on the next message
    elif cfg.get("free_vram", True) and store.get("model"):
        try:
            P.run_hidden(["ollama", "stop", store.get("model")], capture_output=True, timeout=20)
        except Exception:
            pass
    body = {"prompt": prompt, "negative_prompt": negative, "width": width or cfg.get("width", 768), "height": height or cfg.get("height", 768),
            "steps": cfg.get("steps", 25), "cfg_scale": 7, "sampler_name": "Euler a", "batch_size": 1}
    req = urllib.request.Request(cfg.get("url", "http://127.0.0.1:7860").rstrip("/") + "/sdapi/v1/txt2img", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        from armstrong.core import platform as P
        data = json.loads(P.open_url(req, timeout=600).read().decode())
    except urllib.error.HTTPError as e:
        return f"The image server returned an error ({e.code})."
    except urllib.error.URLError:
        return "The image server isn't running. Start your Stable Diffusion web UI with --api."
    imgs = data.get("images") or []
    if not imgs:
        return "The image server returned no picture."
    slug = re.sub(r"[^a-z0-9]+", "-", " ".join(prompt.lower().split()[:5])).strip("-")[:40] or "image"
    path = folder / (time.strftime("%Y%m%d-%H%M%S-") + slug + ".png")
    path.write_bytes(base64.b64decode(imgs[0].split(",", 1)[-1]))
    P.open_external(path)
    return f"Saved and opened {path}"
