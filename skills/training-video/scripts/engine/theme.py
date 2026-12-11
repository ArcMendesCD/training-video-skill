"""The recorded app's colors, font and logo, read while exploring and used for slides and annotations."""
import colorsys
import os
import re

from .common import DEFAULT_COLORS, read_json, write_json

THEME_JS = r"""
() => {
  const rgb = c => { const m = (c || '').match(/rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?/);
    return m && (m[4] === undefined || +m[4] > 0.6) ? [+m[1], +m[2], +m[3]] : null; };
  const hex = a => '#' + a.map(v => Math.round(v).toString(16).padStart(2, '0')).join('');
  const parse = v => { const d = document.createElement('i'); d.style.color = v.trim(); document.body.appendChild(d);
    const c = rgb(getComputedStyle(d).color); d.remove(); return v.trim() && c ? hex(c) : null; };
  const declared = [];
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) declared.push(parse(meta.content));
  const root = getComputedStyle(document.documentElement);
  for (const v of ['--primary', '--primary-color', '--color-primary', '--brand', '--brand-color', '--color-brand',
                   '--bs-primary', '--mdc-theme-primary', '--md-sys-color-primary', '--ion-color-primary',
                   '--theme-color', '--main-color', '--accent-color'])
    if (root.getPropertyValue(v)) declared.push(parse(root.getPropertyValue(v)));
  const colors = {};
  const add = (c, w) => { if (c) { const h = hex(c); colors[h] = (colors[h] || 0) + w; } };
  const area = 1280 * 720;
  const seen = new Set();
  const sel = 'header, nav, aside, [role=banner], [role=navigation], .navbar, .header, .topbar, .sidebar, ' +
              'button, [type=submit], [role=button], .btn, .btn-primary, .button, a';
  for (const el of document.querySelectorAll(sel)) {
    if (seen.has(el) || seen.size > 400) continue;
    seen.add(el);
    const r = el.getBoundingClientRect();
    if (r.width < 8 || r.height < 8 || r.bottom < 0 || r.top > 720) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || +cs.opacity < 0.5) continue;
    const a = Math.min(r.width * r.height, area * 0.15) / area;
    const button = /^(BUTTON|INPUT)$/.test(el.tagName) || /btn|button/i.test(el.className) || el.role === 'button';
    add(rgb(cs.backgroundColor), a + (button ? 0.04 : 0));
    if (el.tagName === 'A') add(rgb(cs.color), 0.01);
  }
  const fill = el => { const cs = getComputedStyle(el);
    return rgb(cs.backgroundColor) || (cs.backgroundImage.includes('gradient') ? rgb(cs.backgroundImage) : null); };
  const canvas = fill(document.body) || fill(document.documentElement) || [255, 255, 255];
  const background = {};
  for (const [x, y] of [[640, 360], [200, 600], [1100, 600], [640, 700], [100, 360]]) {
    let el = document.elementFromPoint(x, y), c = null;
    while (el && !(c = fill(el))) el = el.parentElement;
    const h = hex(c || canvas);
    background[h] = (background[h] || 0) + 1;
  }
  return { declared: declared.filter(Boolean), colors, background,
           font: getComputedStyle(document.body).fontFamily };
}
"""

LOGO_JS = r"""
() => {
  const bad = /avatar|profile|user|photo|account|perfil|usuario|gravatar/i, good = /logo|brand|marca/i;
  let best = null, score = 0;
  for (const el of document.querySelectorAll('img, svg, [class*=logo], [id*=logo], [class*=brand]')) {
    const r = el.getBoundingClientRect();
    if (r.width < 24 || r.height < 14 || r.width > 480 || r.height > 200 || r.top < 0 || r.top > 180) continue;
    const cls = el.className && el.className.baseVal !== undefined ? el.className.baseVal : el.className;
    const link = el.closest('a');
    const attrs = [el.id, cls, el.getAttribute('alt'), el.getAttribute('src'), el.getAttribute('aria-label'),
                   link && link.getAttribute('aria-label'), el.parentElement && el.parentElement.className].join(' ');
    if (bad.test(attrs) || !good.test(attrs)) continue;
    const s = 3 + (el.closest('header, nav, [role=banner]') ? 1 : 0) + (r.left < 400 ? 1 : 0);
    if (s > score) { best = el; score = s; }
  }
  document.querySelectorAll('[data-tv-logo]').forEach(e => e.removeAttribute('data-tv-logo'));
  if (best) best.setAttribute('data-tv-logo', '1');
  return !!best;
}
"""

GENERIC_FONTS = {"sans-serif", "serif", "monospace", "system-ui", "-apple-system", "blinkmacsystemfont", "ui-sans-serif",
                 "inherit", "initial", "helvetica neue", "segoe ui emoji", "apple color emoji"}
ANNOTATION_CHOICES = ["#FF4D4F", "#00B8D9", "#FFB020", "#A259FF"]


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def hex_of(c):
    return "#%02X%02X%02X" % tuple(int(round(v)) for v in c)


def luminance(c):
    def lin(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(v) for v in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mix(a, b, k):
    return tuple(x + (y - x) * k for x, y in zip(a, b))


def hsv(c):
    return colorsys.rgb_to_hsv(*(v / 255 for v in c))


def hue_distance(a, b):
    d = abs(hsv(a)[0] - hsv(b)[0]) * 360
    return min(d, 360 - d)


def chromatic(c):
    _, s, v = hsv(c)
    return s >= 0.3 and 0.2 <= v


def detect(page):
    try:
        return page.evaluate(THEME_JS)
    except Exception:
        return None


def record(project, profile, page):
    """Add what the page shows to theme.json, so every explored screen counts, and return the palette."""
    raw = detect(page)
    if not raw:
        return None
    path = project.path("theme.json")
    data = read_json(path, {}) or {}
    acc = data.setdefault(profile or "default", {"declared": [], "colors": {}, "background": {}, "fonts": {}})
    for h in raw["declared"]:
        if h not in acc["declared"]:
            acc["declared"].append(h)
    for key in ("colors", "background"):
        for h, w in raw[key].items():
            acc[key][h] = round(acc[key].get(h, 0) + w, 4)
        acc[key] = dict(sorted(acc[key].items(), key=lambda kv: -kv[1])[:40])
    for name in re.split(r",", raw.get("font") or "")[:3]:
        name = name.strip().strip("'\"")
        if name and name.lower() not in GENERIC_FONTS:
            acc["fonts"][name] = acc["fonts"].get(name, 0) + 1
    write_json(path, data)
    return palette(acc)


def palette(acc):
    """Slide and annotation colors from the accumulated samples of one profile."""
    neutral = [(w, rgb(h)) for h, w in acc["background"].items() if not chromatic(rgb(h))]
    dark_votes = sum(w for w, c in neutral if luminance(c) < 0.18)
    dark = dark_votes * 2 > sum(w for w, _ in neutral)
    bg = max([(w, c) for w, c in neutral if (luminance(c) < 0.18) == dark] or [(0, (255, 255, 255))])[1]
    groups = {}
    samples = list(acc["colors"].items()) + [(h, w * 0.05) for h, w in acc["background"].items()]
    for h, w in samples:
        c = rgb(h)
        if chromatic(c):
            key = round(hsv(c)[0] * 24) % 24
            groups.setdefault(key, []).append((w, c))
    brand = next((rgb(h) for h in acc["declared"] if chromatic(rgb(h))), None)
    if not brand and groups:
        best = max(groups.values(), key=lambda g: sum(w for w, _ in g))
        brand = max(best)[1]
    if not brand:
        return None
    if luminance(brand) > 0.7:
        brand = mix(brand, (0, 0, 0), 0.35)
    panel = mix(bg, (255, 255, 255), 0.06) if dark else mix((255, 255, 255), brand, 0.06)
    title_text = (255, 255, 255) if contrast(brand, (255, 255, 255)) >= contrast(brand, (22, 27, 38)) else (22, 27, 38)
    annotation = next((rgb(h) for h in ANNOTATION_CHOICES if hue_distance(rgb(h), brand) >= 60), rgb(ANNOTATION_CHOICES[0]))
    fonts = sorted(acc["fonts"], key=lambda f: -acc["fonts"][f])
    return {"colors": {"brand": hex_of(brand), "secondary": hex_of(mix(brand, (0, 0, 0), 0.6)),
                       "annotation": hex_of(annotation), "panel": hex_of(panel), "title_text": hex_of(title_text)},
            "dark": dark, "fonts": fonts[:2]}


def describe(theme):
    if not theme:
        return "theme: no brand color found, slides keep the default palette"
    c = theme["colors"]
    return (f"theme: brand {c['brand']}, annotation {c['annotation']}, {'dark' if theme['dark'] else 'light'}"
            + (f", font {theme['fonts'][0]}" if theme["fonts"] else ""))


def uses_theme(cfg):
    colors = cfg.get("colors")
    return colors != "default" and not (isinstance(colors, dict) and set(DEFAULT_COLORS) <= set(colors))


def resolve(project):
    """Colors and fonts for rendering: what config.json sets, then the detected theme, then the defaults."""
    cfg = project.cfg
    user = {k: v for k, v in cfg["colors"].items() if v} if isinstance(cfg.get("colors"), dict) else {}
    theme = None
    if uses_theme(cfg):
        data = read_json(project.path("theme.json"), {}) or {}
        order = list(cfg.get("profiles") or {}) + list(data)
        theme = next((t for t in (palette(data[p]) for p in order if p in data) if t), None)
    base = theme["colors"] if theme else DEFAULT_COLORS
    return {**base, **user}, (theme or {}).get("fonts") or []


def save_logo(project, page):
    """Screenshot the logo in the app's header to assets/logo_auto.png, once, when config.json asks for it."""
    path = project.path("assets", "logo_auto.png")
    if project.cfg.get("logo") != "auto" or os.path.exists(path):
        return None
    try:
        if not page.evaluate(LOGO_JS):
            return None
        os.makedirs(os.path.dirname(path), exist_ok=True)
        page.locator("[data-tv-logo]").first.screenshot(path=path, omit_background=True, timeout=5000)
        return path
    except Exception:
        return None
