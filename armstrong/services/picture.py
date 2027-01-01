"""Turn pictures into terminal art. Uses Pillow when it's installed (it is by default); without it pictures
are shown as their description. Only loaded when a page with pictures is opened."""
from rich.style import Style
from rich.text import Text

RAMP = " .:-=+*#%@"


def available():
    try:
        import PIL.Image  # noqa: F401
        return True
    except Exception:
        return False


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _open(data, bg):
    import io
    from PIL import Image
    img = Image.open(io.BytesIO(data))
    img.draft("RGB", (640, 640))           # JPEGs decode at a reduced size: much faster, less memory
    img = img.convert("RGBA")
    back = Image.new("RGBA", img.size, _hex(bg) + (255,))
    return Image.alpha_composite(back, img).convert("RGB")


def _trim(img, bg):
    """Cut plain borders (often white or transparent padding) so the picture itself fills the space."""
    from PIL import ImageChops, Image
    try:
        diff = ImageChops.difference(img, Image.new("RGB", img.size, img.getpixel((0, 0))))
        box = diff.convert("L").point(lambda v: 255 if v > 18 else 0).getbbox()
        if box and (box[2] - box[0]) > img.size[0] * 0.3 and (box[3] - box[1]) > img.size[1] * 0.3:
            return img.crop(box)
    except Exception:
        pass
    return img


# 70 steps from light to dark: far more detail than a short ramp
RAMP_FINE = " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"


def to_text(data, cols, mode, fg, bg, max_rows=28):
    """mode 'color' = real colours, two pixels per character cell (clearest), 'ascii' = characters in the theme colour.
    Returns a rich Text, or None if the data isn't a usable picture (too small: icons, tracking pixels)."""
    try:
        img = _open(data, bg)
    except Exception:
        return None
    w, h = img.size
    if w < 40 or h < 40 or w / h > 8 or h / w > 8:      # icons, spacers and thin divider lines aren't worth showing
        return None
    img = _trim(img, bg)
    w, h = img.size
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    cols = max(16, min(cols, w))
    rows = max(1, round(cols * h / w * 0.5))          # terminal cells are about twice as tall as wide
    if rows > max_rows:
        rows = max_rows
        cols = max(16, round(rows * w / h * 2))
    out = Text(no_wrap=True, overflow="crop")
    if mode == "color":
        small = img.resize((cols, rows * 2), Image.LANCZOS)          # sharp downscale keeps edges readable
        small = ImageEnhance.Color(small).enhance(1.15)
        px = small.load()
        cache = {}
        for y in range(rows):
            for x in range(cols):
                key = (px[x, y * 2], px[x, y * 2 + 1])
                st = cache.get(key)
                if st is None:
                    st = cache[key] = Style(color="#%02x%02x%02x" % key[0], bgcolor="#%02x%02x%02x" % key[1])
                out.append("▀", st)
            if y < rows - 1:
                out.append("\n")
        return out
    gray = img.convert("L").resize((cols, rows), Image.LANCZOS)
    # spread the tones out so shapes stand apart (a white plate on a cream table would otherwise be one solid block),
    # then sharpen the edges, which is what the eye uses to recognise things at this size
    even = ImageOps.equalize(gray)
    gray = Image.blend(ImageOps.autocontrast(gray, cutoff=2), even, 0.55)
    gray = gray.filter(ImageFilter.EDGE_ENHANCE_MORE).filter(ImageFilter.UnsharpMask(radius=1, percent=90, threshold=3))
    px = gray.load()
    f, b = _hex(fg), _hex(bg)
    dark_bg = sum(b) < sum(f)
    ramp = RAMP_FINE
    shades = 8
    styles = [Style(color="#%02x%02x%02x" % tuple(int(b[j] + (f[j] - b[j]) * (0.35 + 0.65 * k / (shades - 1))) for j in range(3)))
              for k in range(shades)]
    for y in range(rows):
        for x in range(cols):
            v = px[x, y] / 255
            v = v if dark_bg else 1 - v
            out.append(ramp[min(len(ramp) - 1, int(v * len(ramp)))], styles[min(shades - 1, int(v * shades))])
        if y < rows - 1:
            out.append("\n")
    return out
