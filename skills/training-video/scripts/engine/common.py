"""Project folders, configuration, secrets and variable substitution."""
import copy
import datetime
import json
import os
import re

HOME = os.environ.get("TRAINING_VIDEO_HOME") or os.path.join(os.path.expanduser("~"), ".training-video")
ENV_FILE = os.path.join(HOME, ".env")

DEFAULT_CONFIG = {
    "title": "",
    "resolution": 1080,
    "pace": "normal",
    "subtitles": True,
    "locale": "en-US",
    "colors": {
        "brand": "#1E3A7A",
        "secondary": "#0FA596",
        "annotation": "#FF4D4F",
        "panel": "#EEF2F8",
        "title_text": "#FFFFFF",
    },
    "logo": "",
    "logo_position": "bottom-right",
    "logo_opacity": 0.6,
    "watermark": True,
    "music": "default",
    "music_volume": 0.12,
    "voice": {"name": "en-US-AvaNeural", "rate": "+0%", "pitch": "+0Hz"},
    "allow_changes": False,
    "test_data": [],
    "blur": [],
    "hide": [],
    "profiles": {},
}


class Project:
    """A training video project folder."""

    def __init__(self, path):
        self.dir = os.path.abspath(path)
        if not os.path.isdir(self.dir):
            raise SystemExit(f"Project folder not found: {self.dir}")
        self.cfg = load_config(self.dir)
        self.vars = {}
        self._progress = {}

    def log(self, msg):
        line = f"[{datetime.datetime.now():%H:%M:%S}] {msg}"
        print(line, flush=True)
        with open(os.path.join(self.dir, "log.txt"), "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def progress(self, stage, frac):
        pct = int(frac * 100) // 10 * 10
        if pct != self._progress.get(stage):
            self._progress[stage] = pct
            print(f"  {stage}: {pct}%", flush=True)

    def path(self, *parts):
        return os.path.join(self.dir, *parts)

    def rel(self, p):
        """Resolve a path from the script or config relative to the project folder."""
        if not p:
            return ""
        p = os.path.expandvars(os.path.expanduser(str(p)))
        return p if os.path.isabs(p) else os.path.join(self.dir, p)

    def out_name(self):
        t = self.cfg.get("title") or (read_json(self.path("script.json"), {}) or {}).get("title") or "training"
        return re.sub(r'[<>:"/\\|?*]+', "-", t).strip(" .-")[:120] or "training"


def read_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _merge(base, extra):
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_config(project_dir):
    return _merge(DEFAULT_CONFIG, read_json(os.path.join(project_dir, "config.json"), {}))


def load_env():
    """Load ~/.training-video/.env without overriding variables already set."""
    if not os.path.exists(ENV_FILE):
        return
    with open(ENV_FILE, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


VAR_RE = re.compile(r"\{\{\s*(env:)?([\w.-]+)\s*\}\}")


def fill_vars(value, variables):
    """Replace {{name}} with a captured value and {{env:NAME}} with an environment variable."""
    if value is None:
        return ""

    def rep(m):
        if m.group(1):
            v = os.environ.get(m.group(2))
            if v is None:
                raise KeyError(f"environment variable {m.group(2)} is not set (add it to {ENV_FILE})")
            return v
        k = m.group(2).lower()
        return variables.get(k, m.group(0))

    return VAR_RE.sub(rep, str(value))


def has_secret(value):
    return "{{env:" in str(value or "").replace(" ", "")


def var_name(name):
    return re.sub(r"\W+", "_", str(name or "value")).strip("_").lower()
