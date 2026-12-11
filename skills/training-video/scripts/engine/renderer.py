"""Frame-by-frame composition: screen steps with cursor, annotations and zoom, slides, subtitles and transitions."""
import math
import os
import re
import subprocess
import sys
from collections import OrderedDict
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import theme
from .audio import FFMPEG

FPS = 30
NO_CURSOR = ("goto", "scroll", "key")
SHAPES = ("circle", "box", "arrow", "underline", "spotlight", "none")
CORNERS = ("bottom-right", "bottom-left", "top-right", "top-left")

_FONT_FILES = {
    "regular": ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", "Arial.ttf", "Helvetica.ttc"],
    "semibold": ["seguisb.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf"],
    "bold": ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf"],
}
_FONT_DIRS = ["", os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts"), "/System/Library/Fonts/Supplemental",
              "/Library/Fonts", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu-sans-fonts"]
_USER_FONT_DIRS = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts"),
                   os.path.expanduser("~/Library/Fonts"), os.path.expanduser("~/.local/share/fonts"),
                   "/usr/share/fonts/truetype"]
_font_cache = {}
_app_fonts = {}


def _find_font_files(family):
    """Regular, semibold and bold files of an installed font family, or None when one of them is missing."""
    fam = re.sub(r"[^a-z0-9]", "", family.lower())
    if not fam:
        return None
    found = {}
    for base in _FONT_DIRS[1:] + _USER_FONT_DIRS:
        if not os.path.isdir(base):
            continue
        for name in os.listdir(base):
            stem, ext = os.path.splitext(name)
            if ext.lower() not in (".ttf", ".otf"):
                continue
            s = re.sub(r"[^a-z0-9]", "", stem.lower())
            if not s.startswith(fam) or "italic" in s or "oblique" in s:
                continue
            rest = s[len(fam):]
            weight = {"": "regular", "regular": "regular", "semibold": "semibold", "demibold": "semibold",
                      "sb": "semibold", "bold": "bold", "bd": "bold", "b": "bold"}.get(rest)
            if weight and weight not in found:
                found[weight] = os.path.join(base, name)
    if "regular" not in found or "bold" not in found:
        return None
    found.setdefault("semibold", found["bold"])
    return found


def use_fonts(families):
    """Draw slide text in the app's font when it is installed on this machine."""
    files = next((f for f in (_find_font_files(x) for x in families) if f), None)
    if files != _app_fonts.get("files"):
        _app_fonts["files"] = files
        _font_cache.clear()


def font(size, weight="regular"):
    key = (int(size), weight)
    if key not in _font_cache:
        f = None
        app = (_app_fonts.get("files") or {}).get(weight)
        for name in ([app] if app else []) + _FONT_FILES[weight]:
            for base in _FONT_DIRS:
                try:
                    f = ImageFont.truetype(os.path.join(base, name) if base else name, int(size))
                    break
                except OSError:
                    continue
            if f:
                break
        _font_cache[key] = f or ImageFont.load_default(int(size))
    return _font_cache[key]


def hex_rgb(h, default=(31, 111, 235)):
    try:
        h = h.lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return default


def luminance(rgb):
    return (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255


def ease(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def ease_out(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def lerp(a, b, p):
    return a + (b - a) * p


def wrap(text, fnt, max_w):
    lines, cur = [], ""
    for w in text.split():
        cand = (cur + " " + w).strip()
        if cur and fnt.getlength(cand) > max_w:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines


def fade(img, alpha):
    img = img.copy()
    img.putalpha(img.getchannel("A").point(lambda v: int(v * alpha)))
    return img


class ImageCache:
    def __init__(self, size, n=6):
        self.size, self.n, self.d = size, n, OrderedDict()

    def get(self, path):
        if path in self.d:
            self.d.move_to_end(path)
            return self.d[path]
        img = Image.open(path).convert("RGB")
        if img.size != self.size:
            img = img.resize(self.size, Image.LANCZOS)
        self.d[path] = img
        if len(self.d) > self.n:
            self.d.popitem(last=False)
        return img


def fit_image(path, max_w, max_h, radius=0, upscale=False):
    img = Image.open(path).convert("RGB")
    if upscale and img.size[0] < max_w and img.size[1] < max_h:
        k = min(max_w / img.size[0], max_h / img.size[1])
        img = img.resize((int(img.size[0] * k), int(img.size[1] * k)), Image.LANCZOS)
    img.thumbnail((max_w, max_h), Image.LANCZOS)
    if radius:
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, img.size[0] - 1, img.size[1] - 1], radius, fill=255)
        img = img.convert("RGBA")
        img.putalpha(mask)
    return img


def paste_shadow(canvas, img, xy, radius, blur):
    sh = Image.new("RGBA", (img.size[0] + blur * 4, img.size[1] + blur * 4), (0, 0, 0, 0))
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, img.size[0] - 1, img.size[1] - 1], radius, fill=110)
    sh.paste((0, 0, 0, 255), (blur * 2, blur * 2 + blur // 2), m)
    sh = sh.filter(ImageFilter.GaussianBlur(blur))
    canvas.alpha_composite(sh, (xy[0] - blur * 2, xy[1] - blur * 2))
    canvas.alpha_composite(img if img.mode == "RGBA" else img.convert("RGBA"), xy)


def fit_shape(shape, bbox, W, H):
    """Adapt the requested shape to the element geometry (circles only on compact items, and so on)."""
    if not bbox or shape in (None, "", "none"):
        return shape or "none"
    S = H / 1080
    _, _, w, h = bbox
    area = (w * h) / (W * H)
    ratio = w / max(1.0, h)
    if area > 0.25:
        return "spotlight"
    if shape == "spotlight":
        return "spotlight" if area > 0.004 else "circle"
    if shape == "circle" and (ratio > 2.2 or ratio < 0.45 or max(w, h) > 150 * S):
        return "box"
    if shape == "underline" and (h > 70 * S or ratio < 2):
        return "box"
    if shape == "box" and max(w, h) < 40 * S:
        return "circle"
    if shape == "arrow" and area > 0.08:
        return "box"
    return shape


_LAYERS = OrderedDict()


def draw_annotation(img, bbox, shape, color, p, label="", alpha=1.0, S=1.0):
    """Draw an annotation at progress p (0..1) and opacity alpha over an RGB image; returns a new image."""
    if not bbox or shape in (None, "", "none") or p <= 0 or alpha <= 0:
        return img
    key = (img.size, tuple(round(v, 1) for v in bbox), shape, tuple(color), round(p, 3), label, round(alpha, 3), S)
    if key not in _LAYERS:
        _LAYERS[key] = _annotation_layers(img.size, bbox, shape, color, p, label, alpha, S)
        if len(_LAYERS) > 48:
            _LAYERS.popitem(last=False)
    mask, layer, origin = _LAYERS[key]
    out = Image.composite(Image.new("RGB", img.size, (0, 0, 0)), img, mask) if mask else img.copy()
    if layer:
        out.paste(layer, origin, layer)
    return out


def _annotation_layers(size, bbox, shape, color, p, label, alpha, S):
    """The darkening mask (spotlight only) and the stroke layer with its position; cached between frames."""
    W, H = size
    x, y, w, h = bbox
    cx, cy = x + w / 2, y + h / 2
    mask = None
    if shape == "spotlight":
        mask = Image.new("L", (W, H), int(150 * min(1, p * 1.4) * alpha))
        pad = 12 * S
        ImageDraw.Draw(mask).rounded_rectangle([x - pad, y - pad, x + w + pad, y + h + pad], int(14 * S), fill=0)
        mask = mask.filter(ImageFilter.GaussianBlur(4 * S))
        shape = "box"

    m = int(240 * S)
    rx0, ry0 = max(0, int(x - m)), max(0, int(y - m))
    rx1, ry1 = min(W, int(x + w + m)), min(H, int(y + h + m))
    if rx1 <= rx0 or ry1 <= ry0:
        return mask, None, (0, 0)
    SS = 2  # supersampling for smooth strokes
    layer = Image.new("RGBA", ((rx1 - rx0) * SS, (ry1 - ry0) * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    T = lambda px, py: ((px - rx0) * SS, (py - ry0) * SS)  # noqa: E731
    lw = max(3, int(6 * S)) * SS
    halo = (255, 255, 255, 230)
    col = tuple(color) + (255,)
    label_at = None

    if shape == "circle":
        pad = 16 * S
        rx, ry = max(w / 2 + pad, 30 * S), max(h / 2 + pad, 26 * S)
        box = [*T(cx - rx, cy - ry), *T(cx + rx, cy + ry)]
        end = -200 + 372 * ease_out(p)
        d.arc(box, -200, end, fill=halo, width=lw + 4 * SS)
        d.arc(box, -200, end, fill=col, width=lw)
    elif shape == "box":
        pad = 9 * S
        sc = 1 + 0.12 * (1 - ease_out(p))
        hw, hh = (w / 2 + pad) * sc, (h / 2 + pad) * sc
        box = [*T(cx - hw, cy - hh), *T(cx + hw, cy + hh)]
        d.rounded_rectangle(box, int(10 * S * SS), outline=halo, width=lw + 4 * SS)
        d.rounded_rectangle(box, int(10 * S * SS), outline=col, width=lw)
    elif shape == "underline":
        yy = y + h + 6 * S
        x_end = x + w * ease_out(p)
        d.line([T(x, yy), T(x_end, yy)], fill=halo, width=lw + 4 * SS)
        d.line([T(x, yy), T(x_end, yy)], fill=col, width=lw)
    elif shape == "arrow":
        sx = -1 if cx > W / 2 else 1
        sy = 1 if cy < H / 2 else -1
        tail = (cx + sx * 190 * S, cy + sy * 130 * S)
        label_at = tail
        vx, vy = tail[0] - cx, tail[1] - cy
        n = math.hypot(vx, vy)
        vx, vy = vx / n, vy / n
        tt = min((w / 2 + 10 * S) / abs(vx), (h / 2 + 10 * S) / abs(vy))
        tip = (cx + vx * tt, cy + vy * tt)
        q = ease_out(p)
        end = (lerp(tail[0], tip[0], q), lerp(tail[1], tip[1], q))
        d.line([T(*tail), T(*end)], fill=halo, width=lw + 4 * SS)
        d.line([T(*tail), T(*end)], fill=col, width=lw)
        if q > 0.15:
            hl = 36 * S
            ang = math.atan2(-vy, -vx)
            pts = [end,
                   (end[0] - hl * math.cos(ang - 0.45), end[1] - hl * math.sin(ang - 0.45)),
                   (end[0] - hl * math.cos(ang + 0.45), end[1] - hl * math.sin(ang + 0.45))]
            d.polygon([T(*pt) for pt in pts], fill=col, outline=halo)

    if label and p > 0.5:
        la = min(1, (p - 0.5) / 0.4)
        f = font(26 * S * SS, "semibold")
        bw, bh = f.getlength(label) + 28 * S * SS, 46 * S * SS
        if label_at:
            ly = label_at[1] - (52 * S if label_at[1] < cy else -6 * S)
            lx = label_at[0] - (bw / SS) / 2
        else:
            ly = (y - 64 * S) if y - 70 * S > 0 else (y + h + 18 * S)
            lx = cx - (bw / SS) / 2
        lx = min(max(lx, rx0 + 4), rx1 - bw / SS - 4)
        ly = min(max(ly, ry0 + 4), ry1 - bh / SS - 4)
        bx, by = T(lx, ly)
        d.rounded_rectangle([bx, by, bx + bw, by + bh], int(bh / 2), fill=tuple(color) + (int(240 * la),))
        ink = (22, 27, 38) if luminance(color) > 0.6 else (255, 255, 255)
        d.text((bx + 14 * S * SS, by + bh / 2), label, font=f, fill=ink + (int(255 * la),), anchor="lm")

    layer = layer.reduce(SS)
    if alpha < 1:
        layer = fade(layer, alpha)
    return mask, layer, (rx0, ry0)


def make_cursor(S):
    SS = 4
    pts = [(0, 0), (0, 25), (6, 19.5), (10.5, 29), (14.5, 27), (10.2, 18), (18, 18)]
    sc = 1.35 * S * SS
    w, h = int(22 * sc), int(33 * sc)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    poly = [(2 * SS + px * sc, 2 * SS + py * sc) for px, py in pts]
    sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(sh).polygon([(px + 2 * SS, py + 3 * SS) for px, py in poly], fill=(0, 0, 0, 90))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(2 * SS)))
    ImageDraw.Draw(im).polygon(poly, fill=(255, 255, 255, 255), outline=(20, 20, 20, 255), width=int(1.6 * SS * S) or 1)
    return im.resize((w // SS, h // SS), Image.LANCZOS)


INSTRUCTION_LABEL_RE = re.compile(r"^\s*(do not|don't|only|just\b|example|n[aã]o\b|apenas\b|somente\b)", re.I)


def clean_label(label, element_text):
    """A label names what the element does, never an internal instruction such as "Do not click"."""
    label = (label or "").strip()
    if not label:
        return ""
    if not INSTRUCTION_LABEL_RE.search(label):
        return label[:40]
    return " ".join((element_text or "").split()[:4])[:40]


class Segment:
    transition = "fade"
    audio = None
    audio_offset = 0.4
    chip = ""
    bbox = None
    dd = None
    ta = None
    action = ""

    def render(self, t):
        raise NotImplementedError


class ScreenStep(Segment):
    def __init__(self, R, step, cursor_from, first):
        self.R = R
        self.cap = step["_cap"]
        self.audio = step.get("_audio")
        an = step.get("annotate") or {}
        self.label = clean_label(an.get("label"), self.cap.get("text") or (step.get("target") or {}).get("text"))
        self.transition = "fade" if first else "quick"
        self.action = self.cap["action"]
        self.bbox = self.cap["bbox"]
        self.shape = fit_shape(an.get("shape") or "none", self.bbox, R.W, R.H)
        A = self.audio["dur"] if self.audio else 1.2
        self.audio_offset = 0.25
        self.cursor_from = cursor_from
        if self.bbox:
            x, y, w, h = self.bbox
            self.target = (x + min(w / 2, 40 * R.S + w * 0.15), y + h / 2)
        else:
            self.target = cursor_from
        self.end_cursor = self.target
        self.type_dt = 0.12
        if self.action in NO_CURSOR:
            self.ta, post = 0.35, 0.8
        elif self.action in ("point", "none") or not self.cap.get("after"):
            self.ta, post = None, 0
        else:
            # the screen changes near the end of the sentence, after the narration explains the action
            self.ta = min(max(self.audio_offset + A * 0.72, 1.5), self.audio_offset + A)
            post = (len(self.cap["typing"]) * self.type_dt + 0.7 if self.action == "type" else 0.9) * R.pace
        self.duration = max(self.audio_offset + A + 0.45 * R.pace, (self.ta or 0) + post, 2.2 * R.pace)
        self.dd = self.cap.get("dropdown")
        if self.dd:
            self.ta = min(max(self.audio_offset + A * 0.35, 1.2), self.audio_offset + A)
            if self.dd.get("hover") and self.dd.get("opt"):
                ox, oy, ow, oh = self.dd["opt"]
                self.opt_pos = (ox + min(ow * 0.35, 60 * R.S), oy + oh / 2)
                self.t_move = (self.ta + 0.3, self.ta + 0.8)
                self.t_pick = self.ta + 1.05
                self.end_cursor = self.opt_pos
                post = 2.1
            else:
                post = 1.4
            self.duration = max(self.audio_offset + A + 0.45 * R.pace, self.ta + post, 2.2 * R.pace)
        self.zoom = bool(step.get("zoom")) and self.bbox is not None and self.action not in NO_CURSOR
        if self.zoom:
            _, _, w, h = self.bbox
            self.Z = min(1.8, max(1.25, min(R.W / (w * 5 + 1), R.H / (h * 6 + 1))))
            self.z_out = (self.ta - 0.6, self.ta) if self.ta else (self.duration - 0.7, self.duration)

    def focus_bottom(self):
        """Lowest point the viewer must see in this step (target and open list)."""
        boxes = [self.bbox] + ([self.dd.get("list"), self.dd.get("opt")] if self.dd else [])
        return max((b[1] + b[3] for b in boxes if b), default=0)

    def _base(self, t):
        c, img = self.cap, self.R.imgs
        before = img.get(c["before"])
        if self.ta is None or t < self.ta:
            return before, "b"
        if self.dd:
            opened = img.get(self.dd["open"])
            if not self.dd.get("hover") or t < self.t_move[1]:
                return opened, "d1"
            t_close = self.t_pick + 0.12
            if t < t_close:
                return img.get(self.dd["hover"]), "d2"
            q = (t - t_close) / 0.3
            after = img.get(c["after"])
            if q >= 1:
                return after, "a"
            return Image.blend(img.get(self.dd["hover"]), after, ease(q)), None
        if self.action == "type" and c["typing"]:
            k = int((t - self.ta) / self.type_dt)
            if k < len(c["typing"]):
                return img.get(c["typing"][k]), f"t{k}"
        after = img.get(c["after"]) if c["after"] else before
        q = (t - self.ta - (0.0 if self.action in ("goto", "scroll", "type") else 0.1)) / 0.35
        if q <= 0:
            return before, "b"
        if q >= 1:
            return after, "a"
        return Image.blend(before, after, ease(q)), None

    def render(self, t):
        R = self.R
        img, bkey = self._base(t)
        fresh = bkey is None
        key = [bkey]
        if self.bbox and self.shape != "none" and self.action not in NO_CURSOR:
            p = ease((t - 0.55) / 0.6) if self.shape != "circle" else min(1, max(0, (t - 0.55) / 0.6))
            end = self.ta if self.ta is not None else self.duration - 0.35
            a = 1 - ease((t - end) / (0.3 if self.ta is not None else 0.35))
            if p > 0 and a > 0:
                img = draw_annotation(img, self.bbox, self.shape, R.anno_color, p, self.label, a, R.S)
                fresh = True
                key += [round(p, 3), round(a, 3)]
        if self.dd and not self.dd.get("hover") and t >= self.ta and self.dd.get("list"):
            p2 = ease((t - self.ta - 0.15) / 0.5)
            a2 = 1 - ease((t - (self.duration - 0.35)) / 0.35)
            if p2 > 0 and a2 > 0:
                img = draw_annotation(img, self.dd["list"], "box", R.anno_color, p2, "", a2, R.S)
                fresh = True
                key += ["dd", round(p2, 3), round(a2, 3)]
        z = 1.0
        if self.zoom:
            zin = ease(t / 0.8)
            zout = 1 - ease((t - self.z_out[0]) / (self.z_out[1] - self.z_out[0]))
            z = 1 + (self.Z - 1) * min(zin, zout)
        if self.action in NO_CURSOR:
            pos = self.cursor_from
        else:
            q = ease_out(t / 0.75)
            pos = (lerp(self.cursor_from[0], self.target[0], q), lerp(self.cursor_from[1], self.target[1], q))
            if self.dd and self.dd.get("hover") and t >= self.t_move[0]:
                q2 = ease(min(1.0, (t - self.t_move[0]) / (self.t_move[1] - self.t_move[0])))
                pos = (lerp(self.target[0], self.opt_pos[0], q2), lerp(self.target[1], self.opt_pos[1], q2))
        ripple = 0
        if self.ta is not None and self.action in ("click", "select") and self.ta <= t <= self.ta + 0.45:
            ripple = (t - self.ta) / 0.45
        if self.dd and self.dd.get("hover") and self.t_pick <= t <= self.t_pick + 0.45:
            ripple = (t - self.t_pick) / 0.45
        if not fresh:
            img = img.copy()
        if ripple:
            d = ImageDraw.Draw(img, "RGBA")
            r = (12 + 34 * ease_out(ripple)) * R.S
            d.ellipse([pos[0] - r, pos[1] - r, pos[0] + r, pos[1] + r],
                      outline=tuple(R.anno_color) + (int(255 * (1 - ripple)),), width=max(2, int(4 * R.S)))
            d.ellipse([pos[0] - r * 0.5, pos[1] - r * 0.5, pos[0] + r * 0.5, pos[1] + r * 0.5],
                      fill=(255, 255, 255, int(120 * (1 - ripple))))
        img.paste(R.cursor, (int(pos[0] - 2 * R.S), int(pos[1] - 2 * R.S)), R.cursor)
        key += [int(pos[0]), int(pos[1]), round(ripple, 3)]
        if z > 1.001:
            img = R.zoom(img, z, self.target, self.Z)
            key.append(round(z, 4))
        return img, (tuple(key) if bkey else None)


class TitleSlide(Segment):
    def __init__(self, R, scene):
        self.R = R
        self.audio = scene.get("_audio")
        self.audio_offset = 0.6
        A = self.audio["dur"] if self.audio else 2.0
        self.duration = max(self.audio_offset + A + 1.0, 4.0)
        S, W, H = R.S, R.W, R.H
        self.bg = R.gradient_bg()
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        if R.logo_img:
            lg = R.logo_img.copy()
            lg.thumbnail((int(380 * S), int(160 * S)), Image.LANCZOS)
            layer.alpha_composite(lg, (int((W - lg.size[0]) / 2), int(H * 0.13)))
        y = H * 0.40
        ft = font(84 * S, "bold")
        for ln in wrap(scene.get("title") or "", ft, W * 0.8)[:3]:
            d.text((W / 2, y), ln, font=ft, fill=R.title_text + (255,), anchor="mm")
            y += 100 * S
        self.bar_y = y - 30 * S
        fs = font(38 * S)
        y += 30 * S
        for ln in wrap(scene.get("subtitle") or "", fs, W * 0.7)[:2]:
            d.text((W / 2, y), ln, font=fs, fill=R.title_text + (215,), anchor="mm")
            y += 52 * S
        self.layer = layer
        self._static = None

    def render(self, t):
        R = self.R
        p = ease((t - 0.2) / 0.9)
        if p >= 1 and self._static is not None:
            return self._static, ("title", id(self))
        img = self.bg.copy().convert("RGBA")
        img.alpha_composite(self.layer if p >= 1 else fade(self.layer, p), (0, int(24 * R.S * (1 - p))))
        bw = 220 * R.S * ease_out((t - 0.5) / 0.8)
        if bw > 1:
            ImageDraw.Draw(img).rounded_rectangle(
                [R.W / 2 - bw / 2, self.bar_y, R.W / 2 + bw / 2, self.bar_y + 6 * R.S], 3, fill=R.title_text + (230,))
        img = img.convert("RGB")
        if p >= 1 and t > 1.4:
            self._static = img
            return img, ("title", id(self))
        return img, None


class BulletSlide(Segment):
    def __init__(self, R, scene):
        self.R = R
        self.audio = scene.get("_audio")
        self.audio_offset = 0.5
        A = self.audio["dur"] if self.audio else 2.5
        self.duration = max(self.audio_offset + A + 0.8, 3.5)
        S, W, H = R.S, R.W, R.H
        bg = Image.new("RGBA", (W, H), R.panel + (255,))
        deco = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(deco).ellipse([W - 380 * S, -260 * S, W + 260 * S, 380 * S], fill=R.accent + (22,))
        bg.alpha_composite(deco)
        d = ImageDraw.Draw(bg)
        d.rectangle([0, 0, 18 * S, H], fill=R.accent + (255,))
        image = R.project.rel(scene.get("image"))
        has_img = bool(image) and os.path.exists(image)
        text_w = W * (0.48 if has_img else 0.8)
        ft = font(62 * S, "bold")
        y = 120 * S
        for ln in wrap(scene.get("title") or "", ft, text_w)[:2]:
            d.text((120 * S, y), ln, font=ft, fill=R.dark_text + (255,))
            y += 78 * S
        d.rounded_rectangle([120 * S, y + 14 * S, 220 * S, y + 22 * S], 4, fill=R.accent + (255,))
        if has_img:
            im = fit_image(image, int(W * 0.38), int(H * 0.62), radius=int(18 * S))
            paste_shadow(bg, im, (int(W * 0.57 + (W * 0.38 - im.size[0]) / 2), int((H - im.size[1]) / 2 + 30 * S)),
                         int(18 * S), int(14 * S))
        self.bg = bg.convert("RGB")
        self.items = []
        fb = font(40 * S)
        y += 80 * S
        for bullet in [str(x) for x in (scene.get("bullets") or [])][:7]:
            lines = wrap(bullet, fb, text_w - 60 * S)[:3]
            hgt = len(lines) * 54 * S + 26 * S
            lay = Image.new("RGBA", (int(text_w + 40 * S), int(hgt)), (0, 0, 0, 0))
            dd = ImageDraw.Draw(lay)
            dd.ellipse([0, 17 * S, 18 * S, 35 * S], fill=R.accent + (255,))
            for i, ln in enumerate(lines):
                dd.text((44 * S, i * 54 * S), ln, font=fb, fill=R.body_text + (255,))
            self.items.append((lay, int(120 * S), int(y)))
            y += hgt
        span = (A * 0.75) if self.audio else 1.5
        self.times = [self.audio_offset + 0.2 + i * span / max(1, len(self.items)) for i in range(len(self.items))]

    def render(self, t):
        state, img = [], None
        for (lay, x, y), t0 in zip(self.items, self.times):
            p = ease((t - t0) / 0.45)
            state.append(round(p, 3))
            if p <= 0:
                continue
            if img is None:
                img = self.bg.copy()
            item = lay if p >= 1 else fade(lay, p)
            img.paste(item, (int(x + 30 * self.R.S * (1 - p)), y), item)
        return (img or self.bg), ("bullets", id(self), tuple(state))


class ImageCard(Segment):
    """A prepared image (message mockup, receipt, diagram) centred on the slide background."""

    def __init__(self, R, scene):
        self.R = R
        self.audio = scene.get("_audio")
        self.audio_offset = 0.5
        A = self.audio["dur"] if self.audio else 3.0
        self.duration = max(self.audio_offset + A + 0.8, 4.0)
        S, W, H = R.S, R.W, R.H
        bg = Image.new("RGBA", (W, H), R.panel + (255,))
        top = 0
        title = (scene.get("title") or "").strip()
        if title:
            ImageDraw.Draw(bg).text((W / 2, 70 * S), title[:80], font=font(44 * S, "bold"), fill=R.accent + (255,),
                                    anchor="mm")
            top = int(70 * S)
        y0, y1 = top + int(40 * S), H - int((200 if R.subtitles else 50) * S)
        im = fit_image(R.project.rel(scene["file"]), int(W * 0.86), y1 - y0, radius=int(18 * S), upscale=True)
        paste_shadow(bg, im, (int((W - im.size[0]) / 2), int(y0 + (y1 - y0 - im.size[1]) / 2)), int(18 * S), int(22 * S))
        self.frame = bg.convert("RGB")

    def render(self, t):
        z = 1 + 0.03 * (t / self.duration)
        return self.R.zoom(self.frame, z, (self.R.W / 2, self.R.H / 2), 1.03), None


def load_logo(path):
    """Logo as cropped RGBA; a flat white background is made transparent."""
    img = Image.open(path).convert("RGBA")
    a = np.array(img)
    if a[..., 3].min() == 255:
        rgb = a[..., :3].astype(int)
        corners = np.concatenate([rgb[:3, :3].reshape(-1, 3), rgb[:3, -3:].reshape(-1, 3),
                                  rgb[-3:, :3].reshape(-1, 3), rgb[-3:, -3:].reshape(-1, 3)])
        if corners.min() > 230:
            a[..., 3] = np.clip((250 - rgb.min(axis=2)) * 12, 0, 255).astype(np.uint8)
            img = Image.fromarray(a, "RGBA")
    bbox = img.getchannel("A").getbbox()
    return img.crop(bbox) if bbox else img


class Renderer:
    def __init__(self, project, height, subtitles=None):
        cfg = project.cfg
        colors, fonts = theme.resolve(project)
        use_fonts(fonts)
        self.project = project
        self.H = height
        self.W = 1280 * height // 720
        self.S = height / 1080
        self.brand = hex_rgb(colors.get("brand"))
        self.anno_color = hex_rgb(colors.get("annotation"), (255, 77, 79))
        self.secondary = hex_rgb(colors["secondary"]) if colors.get("secondary") else tuple(int(v * 0.35) for v in self.brand)
        self.title_text = hex_rgb(colors.get("title_text"), (255, 255, 255))
        self.panel = hex_rgb(colors.get("panel"), (245, 247, 251))
        dark = luminance(self.panel) < 0.45
        self.dark_text = (245, 247, 251) if dark else (22, 27, 38)
        self.body_text = (210, 216, 228) if dark else (55, 62, 78)
        self.pace = 0.7 if cfg.get("pace") == "fast" else 1.0
        self.subtitles = cfg.get("subtitles", True) if subtitles is None else subtitles
        # slide accent: brand color, or a readable fallback when it disappears on the panel color
        self.accent = self.brand
        tint = (255, 255, 255) if dark else (0, 0, 0)
        shade = tuple(int(b + (t - b) * 0.4) for b, t in zip(self.brand, tint))
        for candidate in (self.brand, shade, self.title_text, self.dark_text):
            if abs(luminance(candidate) - luminance(self.panel)) > 0.18:
                self.accent = candidate
                break
        self.imgs = ImageCache((self.W, self.H))
        self.cursor = make_cursor(self.S)
        self._sprites = {}
        self._gradient = None
        self.logo_img = self.wm_sprite = self.corner_sprite = None
        self.logo_pos = cfg.get("logo_position") if cfg.get("logo_position") in CORNERS else "bottom-right"
        self.watermark = cfg.get("watermark", True)
        logo = project.path("assets", "logo_auto.png") if cfg.get("logo") == "auto" else project.rel(cfg.get("logo"))
        if logo and os.path.exists(logo):
            try:
                self.logo_img = load_logo(logo)
                self.wm_sprite = self._logo_sprite(160, 70, float(cfg.get("logo_opacity", 0.6)), plate=True)
                self.corner_sprite = self._logo_sprite(150, 70, 1.0)
            except Exception as e:
                project.log(f"Logo ignored ({e})")

    def _logo_sprite(self, max_w, max_h, opacity, plate=False):
        sp = self.logo_img.copy()
        sp.thumbnail((int(max_w * self.S), int(max_h * self.S)), Image.LANCZOS)
        if opacity < 1:
            sp = fade(sp, opacity)
        if not plate:
            return sp
        # a light plate keeps the watermark readable over any screen
        pad = int(10 * self.S)
        card = Image.new("RGBA", (sp.size[0] + 2 * pad, sp.size[1] + 2 * pad), (0, 0, 0, 0))
        ImageDraw.Draw(card).rounded_rectangle([0, 0, card.size[0] - 1, card.size[1] - 1], int(10 * self.S),
                                               fill=(255, 255, 255, int(255 * (0.6 + 0.35 * opacity))))
        card.alpha_composite(sp, (pad, pad))
        return card

    def logo_xy(self, sp, pos):
        m = int(34 * self.S)
        x = m if pos.endswith("left") else self.W - sp.size[0] - m
        y = m if pos.startswith("top") else self.H - sp.size[1] - m
        return x, y

    def logo_place(self, seg, sp):
        """Use the configured corner, or another one when the logo would cover what the step highlights."""
        boxes = [b for b in [seg.bbox] + ([seg.dd.get("list"), seg.dd.get("opt")] if seg.dd else []) if b]
        pad = 24 * self.S
        for pos in [self.logo_pos] + [c for c in CORNERS if c != self.logo_pos]:
            x, y = self.logo_xy(sp, pos)
            if not any(x - pad < bx + bw and bx < x + sp.size[0] + pad and y - pad < by + bh and by < y + sp.size[1] + pad
                       for bx, by, bw, bh in boxes):
                return x, y
        return None

    def logo_for(self, seg):
        if not self.logo_img or isinstance(seg, TitleSlide):
            return None
        if isinstance(seg, (BulletSlide, ImageCard)):
            return self.corner_sprite
        return self.wm_sprite if self.watermark else None

    def gradient_bg(self):
        if self._gradient is None:
            W, H, S = self.W, self.H, self.S
            c1, c2 = np.array(self.brand, dtype=float), np.array(self.secondary, dtype=float)
            yy, xx = np.mgrid[0:H, 0:W]
            k = np.clip((xx / W) * 0.55 + (yy / H) * 0.45, 0, 1)[..., None]
            img = Image.fromarray((c1 * (1 - k) + c2 * k).astype(np.uint8), "RGB").convert("RGBA")
            deco = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            d = ImageDraw.Draw(deco)
            d.ellipse([W - 520 * S, -300 * S, W + 300 * S, 520 * S], fill=(255, 255, 255, 18))
            d.ellipse([-260 * S, H - 360 * S, 420 * S, H + 320 * S], fill=(255, 255, 255, 12))
            self._gradient = Image.alpha_composite(img, deco).convert("RGB")
        return self._gradient

    def zoom(self, img, z, target, zmax):
        W, H = self.W, self.H
        cw, ch = W / z, H / z
        k = min(1, (z - 1) / max(1e-6, zmax - 1))
        cx = min(max(lerp(W / 2, target[0], k), cw / 2), W - cw / 2)
        cy = min(max(lerp(H / 2, target[1], k), ch / 2), H - ch / 2)
        return img.resize((W, H), Image.BILINEAR, box=(cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2))

    def subtitle_sprite(self, text):
        if text not in self._sprites:
            S = self.S
            f = font(40 * S, "semibold")
            lines = wrap(text, f, self.W * 0.72)[:3]
            lh = 54 * S
            bw = int(max(f.getlength(ln) for ln in lines) + 56 * S)
            bh = int(len(lines) * lh + 28 * S)
            sp = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
            d = ImageDraw.Draw(sp)
            d.rounded_rectangle([0, 0, bw - 1, bh - 1], int(14 * S), fill=(10, 12, 18, 185))
            for i, ln in enumerate(lines):
                d.text((bw / 2, 14 * S + i * lh + lh / 2), ln, font=f, fill=(255, 255, 255, 255), anchor="mm")
            self._sprites[text] = sp
        return self._sprites[text]

    def chip_sprite(self, text):
        key = ("chip", text)
        if key not in self._sprites:
            S = self.S
            f = font(30 * S, "semibold")
            bw, bh = int(f.getlength(text) + 60 * S), int(58 * S)
            sp = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
            d = ImageDraw.Draw(sp)
            d.rounded_rectangle([0, 0, bw - 1, bh - 1], int(12 * S), fill=self.brand + (235,))
            ink = (22, 27, 38) if luminance(self.brand) > 0.6 else (255, 255, 255)
            d.rectangle([0, 0, int(8 * S), bh], fill=ink + (200,))
            d.text((30 * S, bh / 2), text, font=f, fill=ink + (255,), anchor="lm")
            self._sprites[key] = sp
        return self._sprites[key]

    def build(self, script):
        """Create the segments, their timing, the subtitle cues and the narration placements."""
        segs, meta = [], []
        cursor = (self.W * 0.55, self.H * 0.55)
        for si, scene in enumerate(script["scenes"]):
            kind = scene.get("type")
            if kind in ("intro", "outro"):
                segs.append(TitleSlide(self, scene))
            elif kind == "slide":
                segs.append(BulletSlide(self, scene))
            elif kind == "image":
                segs.append(ImageCard(self, scene))
            elif kind == "screen":
                first = True
                for step in scene.get("steps") or []:
                    if not (step.get("_cap") or {}).get("before"):
                        continue
                    seg = ScreenStep(self, step, cursor, first)
                    if first and scene.get("section"):
                        seg.chip = scene["section"][:60]
                    segs.append(seg)
                    meta.append({"id": step["_id"], "scene": si, "narration": step.get("narration", "")})
                    if seg.action not in NO_CURSOR:
                        cursor = seg.end_cursor
                    first = False
                continue
            else:
                continue
            meta.append({"id": None, "scene": si, "narration": scene.get("narration", "")})
        t = 0
        for s in segs:
            s.frames = max(1, round(s.duration * FPS))
            s.start = t / FPS
            t += s.frames
        self.total = t / FPS
        self.cues, self.placements = [], []
        for s in segs:
            if s.audio:
                a0 = s.start + s.audio_offset
                self.placements.append((a0, s.audio["path"]))
                self.cues += [(a0 + a, a0 + b, txt) for a, b, txt in s.audio["cues"]]
        self.segments, self.meta, self.script = segs, meta, script
        return self.total

    def timeline(self):
        out = []
        for n, (s, m) in enumerate(zip(self.segments, self.meta)):
            out.append({
                "n": n, "start": round(s.start, 2), "duration": round(s.frames / FPS, 2), "kind": type(s).__name__,
                "action": s.action, "action_at": round(s.start + s.ta, 2) if s.ta else None,
                "id": m["id"], "scene": m["scene"], "narration": m["narration"] or "",
                "audio_start": round(s.start + s.audio_offset, 2) if s.audio else None,
                "audio_dur": round(s.audio["dur"], 2) if s.audio else None,
            })
        return out

    def _overlay(self, s, img, t, gt, cue):
        logo = self.logo_for(s)
        logo_at = self.logo_place(s, logo) if logo else None
        chip = 0
        if s.chip and t < 4.2:
            chip = max(0.0, min(ease_out((t - 0.3) / 0.45), 1 - ease((t - 3.7) / 0.45)))
        if not (chip or cue or logo_at):
            return img
        frame = img.copy()
        if logo_at:
            frame.paste(logo, logo_at, logo)
        if chip:
            sp = self.chip_sprite(s.chip)
            sp = sp if chip >= 1 else fade(sp, chip)
            chip_y = 40 * self.S
            if logo and self.logo_pos == "top-left":
                chip_y = self.logo_xy(logo, "top-left")[1] + logo.size[1] + 14 * self.S
            frame.paste(sp, (int(48 * self.S - 40 * self.S * (1 - chip)), int(chip_y)), sp)
        if cue:
            sp = self.subtitle_sprite(cue)
            y = self.H - sp.size[1] - 52 * self.S
            if isinstance(s, ScreenStep) and s.focus_bottom() > y - 16 * self.S:
                y = 118 * self.S  # the step's focus is at the bottom: move the subtitle to the top
            frame.paste(sp, (int((self.W - sp.size[0]) / 2), int(y)), sp)
        return frame

    def render_range(self, first, last, out_path, threads=0):
        """Encode segments [first, last) to out_path."""
        W, H = self.W, self.H
        cmd = [FFMPEG, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
               "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-pix_fmt", "yuv420p", "-tune", "animation"] + (["-threads", str(threads)] if threads else []) + [out_path]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        ci = 0
        prev_last = last_key = last_bytes = None
        if first > 0:
            prev = self.segments[first - 1]
            prev_last = prev.render((prev.frames - 1) / FPS)[0]
        try:
            for s in self.segments[first:last]:
                trans = {"fade": 0.5, "quick": 0.22}.get(s.transition, 0)
                img = None
                for i in range(s.frames):
                    t = i / FPS
                    gt = s.start + t
                    img, key = s.render(t)
                    if prev_last is not None and t < trans:
                        img = Image.blend(prev_last, img, ease(t / trans))
                        key = None
                    if s.chip and t < 4.2:
                        key = None
                    while ci < len(self.cues) and self.cues[ci][1] < gt:
                        ci += 1
                    cue = self.cues[ci][2] if self.subtitles and ci < len(self.cues) and self.cues[ci][0] <= gt else None
                    full_key = (id(s), key, cue) if key is not None else None
                    if full_key is None or full_key != last_key:
                        last_bytes = self._overlay(s, img, t, gt, cue).tobytes()
                        last_key = full_key
                    proc.stdin.write(last_bytes)
                prev_last = img
            proc.stdin.close()
            err = proc.stderr.read().decode(errors="replace")
            if proc.wait() != 0:
                raise RuntimeError("ffmpeg video encoding failed: " + err[-800:])
        except BaseException:
            proc.kill()
            raise

    def render(self, out_path):
        """Render the video in parallel parts on every CPU core, then join them without re-encoding."""
        parts = _split(self.segments, render_workers())
        self.project.log(f"  {len(parts)} parallel part(s)")
        if len(parts) == 1:
            self.render_range(0, len(self.segments), out_path)
            return
        base = os.path.splitext(out_path)[0]
        paths = [f"{base}.part{k:02d}.mp4" for k in range(len(parts))]
        jobs = [(self.project.dir, self.H, self.subtitles, self.script, a, b, p) for (a, b), p in zip(parts, paths)]
        try:
            with ProcessPoolExecutor(len(parts)) as pool:
                list(pool.map(_render_part, jobs))
        except Exception as e:
            if "ffmpeg" in str(e):
                raise
            self.project.log(f"Parallel rendering unavailable ({str(e)[:80]}); rendering in one process")
            self.render_range(0, len(self.segments), out_path)
            return
        listing = base + ".parts.txt"
        with open(listing, "w", encoding="utf-8") as f:
            f.writelines(f"file '{os.path.abspath(p)}'\n" for p in paths)
        r = subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", listing,
                            "-c", "copy", out_path], capture_output=True, text=True)
        for p in paths + [listing]:
            os.remove(p)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg could not join the rendered parts: " + r.stderr[-800:])


def _available_memory_gb():
    try:
        if sys.platform == "win32":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + \
                           [(n, ctypes.c_ulonglong) for n in ("total", "avail", "pfile", "apfile", "virt", "avirt", "aext")]

            st = Status()
            st.length = ctypes.sizeof(Status)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return st.avail / 2 ** 30
        page = os.sysconf("SC_PAGE_SIZE")
        try:
            return page * os.sysconf("SC_AVPHYS_PAGES") / 2 ** 30
        except (ValueError, OSError):
            return page * os.sysconf("SC_PHYS_PAGES") / 2 ** 30 * 0.4  # macOS reports no free-page count
    except Exception:
        return 2.0


def render_workers():
    """Parallel render processes, each needing about 0.7 GB at 1080p: limited by free memory, CPU cores and 4.

    TRAINING_VIDEO_WORKERS overrides it (1 disables parallel rendering)."""
    if os.environ.get("TRAINING_VIDEO_WORKERS", "").isdigit():
        return max(1, int(os.environ["TRAINING_VIDEO_WORKERS"]))
    return max(1, min((os.cpu_count() or 2) - 1, 4, int((_available_memory_gb() - 0.5) / 0.7)))


def _split(segments, n):
    """Split segment indexes into up to n consecutive ranges with similar frame counts."""
    total = sum(s.frames for s in segments)
    ranges, start, acc = [], 0, 0
    for i, s in enumerate(segments):
        acc += s.frames
        if acc >= total * (len(ranges) + 1) / n and i + 1 < len(segments):
            ranges.append((start, i + 1))
            start = i + 1
    ranges.append((start, len(segments)))
    return ranges


def _render_part(job):
    from .common import Project

    project_dir, height, subtitles, script, first, last, path = job
    R = Renderer(Project(project_dir), height, subtitles)
    R.build(script)
    R.render_range(first, last, path, threads=2)
    return path


def annotated_still(R, step, out_path):
    """A still image of a step with its annotation, used by the written guide."""
    cap = step.get("_cap") or {}
    if not cap.get("before"):
        return None
    dd = cap.get("dropdown")
    img = Image.open((dd.get("hover") or dd.get("open")) if dd else cap["before"]).convert("RGB")
    if img.size != (R.W, R.H):
        img = img.resize((R.W, R.H), Image.LANCZOS)
    an = step.get("annotate") or {}
    label = clean_label(an.get("label"), cap.get("text") or (step.get("target") or {}).get("text"))
    if dd:
        img = draw_annotation(img, dd.get("list"), "box", R.anno_color, 1.0, label, 1.0, R.S)
    else:
        shape = an.get("shape") if an.get("shape") not in (None, "", "none") else "box"
        img = draw_annotation(img, cap.get("bbox"), fit_shape(shape, cap.get("bbox"), R.W, R.H), R.anno_color, 1.0,
                              label, 1.0, R.S)
    img.save(out_path, "JPEG", quality=88)
    return out_path
