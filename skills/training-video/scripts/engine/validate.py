"""Reads the final video back: extracts frames from the MP4 into contact sheets for visual review, and checks
audio, subtitles and screens automatically."""
import json
import math
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageDraw

from .audio import FFMPEG
from .renderer import font

RATE = 16000
WIN = 0.1
PENALTY = {"error": 12, "warning": 3, "info": 0}
CHECKLIST = [
    "Every annotation sits on the element the narration mentions, while it mentions it",
    "No real personal data is readable (names, IDs, phones, emails of real people)",
    "No error page, spinner, blank page or unexpected modal",
    "Every click's \"result\" frame shows the expected outcome",
    "Subtitles are readable and never cover the highlighted element",
    "Slides and image cards have correct text with nothing cut off",
    "Intro and outro match what the video actually shows",
]


def probe(video):
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", video], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    info = {"duration": None, "width": None, "height": None, "fps": None, "audio": "Audio:" in r.stderr}
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    if m:
        info["duration"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    m = re.search(r"Video: .*?(\d{3,5})x(\d{3,5}).*?([\d.]+) fps", r.stderr)
    if m:
        info.update(width=int(m.group(1)), height=int(m.group(2)), fps=float(m.group(3)))
    return info


def frame_at(video, t, path, width=640):
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-ss", f"{max(0, t):.3f}", "-i", video, "-frames:v", "1",
                    "-vf", f"scale={width}:-2", "-q:v", "3", path], capture_output=True)
    return path if os.path.exists(path) else None


def audio_levels(video):
    """Mono samples and loudness in dBFS per 100 ms window."""
    r = subprocess.run([FFMPEG, "-loglevel", "error", "-i", video, "-vn", "-ac", "1", "-ar", str(RATE), "-f", "s16le",
                        "pipe:1"], capture_output=True)
    a = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768
    n = int(RATE * WIN)
    k = len(a) // n
    if k == 0:
        return a, np.array([])
    rms = np.sqrt(np.mean(a[:k * n].reshape(k, n) ** 2, axis=1) + 1e-12)
    return a, 20 * np.log10(rms)


def read_srt(path):
    def ts(s):
        h, m, rest = s.split(":")
        sec, ms = rest.split(",")
        return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000

    out = []
    with open(path, encoding="utf-8") as f:
        blocks = re.split(r"\n\s*\n", f.read().strip())
    for block in blocks:
        lines = block.strip().splitlines()
        if len(lines) >= 3 and "-->" in lines[1]:
            a, b = [x.strip() for x in lines[1].split("-->")]
            out.append((ts(a), ts(b), " ".join(lines[2:])))
    return out


def clock(t):
    return f"{int(t // 60):02d}:{t % 60:04.1f}"


def contact_sheets(items, out_dir, prefix="sheet", cols=3, rows=4, width=600):
    """items: [(image, caption)] -> grid sheets with a two-line caption under each frame."""
    f, fb = font(17), font(18, "bold")
    sheets, per = [], cols * rows
    h = int(width * 9 / 16)
    cell_h = h + 64
    for k in range(0, len(items), per):
        group = items[k:k + per]
        sheet = Image.new("RGB", (cols * (width + 10) + 10, math.ceil(len(group) / cols) * (cell_h + 10) + 10), (30, 32, 38))
        d = ImageDraw.Draw(sheet)
        for i, (img, caption) in enumerate(group):
            x, y = 10 + (i % cols) * (width + 10), 10 + (i // cols) * (cell_h + 10)
            if img and os.path.exists(img):
                im = Image.open(img).convert("RGB")
                im.thumbnail((width, h))
                sheet.paste(im, (x, y))
            head, _, tail = caption.partition("\n")
            d.text((x + 2, y + h + 6), head[:70], font=fb, fill=(255, 220, 120))
            d.text((x + 2, y + h + 32), tail[:72], font=f, fill=(225, 228, 235))
        path = os.path.join(out_dir, f"{prefix}_{k // per + 1:02d}.jpg")
        sheet.save(path, quality=84)
        sheets.append(path)
    return sheets


def _check_audio(video, timeline, add):
    samples, db = audio_levels(video)
    if not len(samples):
        add("error", "audio", "no audio could be decoded")
        return
    clipped = int(np.sum(np.abs(samples) > 0.995))
    if clipped > RATE * 0.01:
        add("warning", "audio", f"{clipped} clipped samples; lower the music or voice volume")
    voiced = []
    for s in timeline:
        if not s.get("audio_dur"):
            continue
        seg = db[int(s["audio_start"] / WIN): int((s["audio_start"] + s["audio_dur"]) / WIN)]
        if len(seg) == 0:
            continue
        voiced.append(seg)
        heard = float(np.mean(seg > -42))
        if heard < 0.35:
            add("error", f"seg {s['n']} ({clock(s['start'])})", f"narration expected but almost silent ({heard:.0%} audible)")
    if voiced:
        v = np.concatenate(voiced)
        level = float(np.mean(v[v > -42])) if np.any(v > -42) else -99
        if level < -30:
            add("warning", "audio", f"voice is quiet (average {level:.1f} dBFS; aim for -24 to -14)")
        elif level > -10:
            add("warning", "audio", f"voice is too loud (average {level:.1f} dBFS)")
    run = 0
    for i, x in enumerate(db):
        run = run + 1 if x < -60 else 0
        if run * WIN == 3.0:
            add("warning", clock(i * WIN - 3), "3 s or more of complete silence")


def _check_subtitles(video, total, add):
    srt = os.path.splitext(video)[0] + ".srt"
    if not os.path.exists(srt):
        add("warning", "subtitles", ".srt file not found next to the video")
        return []
    cues = read_srt(srt)
    for i, (a, b, t) in enumerate(cues):
        cps = len(t) / max(b - a, 0.01)
        if cps > 21:
            add("warning", f"subtitle {i + 1} ({clock(a)})", f"too fast ({cps:.0f} characters/s): \"{t[:50]}\"")
        if i and a < cues[i - 1][1] - 0.05:
            add("warning", f"subtitle {i + 1} ({clock(a)})", "overlaps the previous one")
        if b > total + 0.5:
            add("error", f"subtitle {i + 1}", "ends after the end of the video")
    return cues


def _marks(s):
    """Moments worth seeing: just before and just after an action, otherwise one frame once everything is shown."""
    t0, dur = s["start"], s["duration"]
    if s.get("action_at"):
        return [("action", s["action_at"] - 0.15), ("result", min(t0 + dur - 0.1, s["action_at"] + 0.6))]
    return [("shown", t0 + dur * (0.85 if s["kind"] == "BulletSlide" else 0.6))]


def _check_frames(video, timeline, frames_dir, add):
    jobs = [(s, label, t) for s in timeline for label, t in _marks(s)]
    with ThreadPoolExecutor(4) as pool:
        paths = list(pool.map(lambda j: frame_at(video, j[2], os.path.join(frames_dir, f"s{j[0]['n']:03d}_{j[1]}.jpg")),
                              jobs))
    items, by_seg = [], {}
    for (s, label, t), p in zip(jobs, paths):
        n = s["n"]
        sid = f" [{s['id']}]" if s.get("id") else ""
        items.append((p, f"#{n} {clock(t)} {s['kind']}{sid} {s.get('action') or ''} | {label}\n{s['narration'][:70]}"))
        by_seg.setdefault(n, []).append(p)
        if not p:
            add("error", f"seg {n}", f"could not extract the {label} frame")
            continue
        a = np.asarray(Image.open(p).convert("L"), dtype=np.float32)
        if a.mean() < 12:
            add("error", f"seg {n} ({clock(s['start'])})", f"black frame ({label})")
        elif a.mean() > 246 and a.std() < 5:
            add("warning", f"seg {n} ({clock(s['start'])})", f"almost blank screen ({label}); did the page load?")
    for s in timeline:
        imgs = by_seg.get(s["n"], [])
        if s.get("action") in ("click", "type", "select") and len(imgs) == 2 and all(imgs):
            a = np.asarray(Image.open(imgs[0]).convert("L"), dtype=np.float32)
            b = np.asarray(Image.open(imgs[1]).convert("L"), dtype=np.float32)
            if a.shape == b.shape and np.mean(np.abs(a - b)) < 0.6:
                add("info", f"seg {s['n']} [{s.get('id')}]", f"{s['action']} without a visible change on screen; check it")
        if s["kind"] == "ScreenStep" and s["duration"] > 30:
            add("warning", f"seg {s['n']} [{s.get('id')}]", f"long step ({s['duration']:.0f}s) on one screen; split the narration")
    return items


def validate(project_dir, video, log=print):
    out = os.path.join(project_dir, "validation")
    frames_dir = os.path.join(out, "frames")
    os.makedirs(frames_dir, exist_ok=True)
    for folder, prefix in ((frames_dir, ""), (out, "sheet_")):
        for f in os.listdir(folder):
            if f.startswith(prefix) and f.endswith(".jpg"):
                os.remove(os.path.join(folder, f))
    with open(os.path.join(project_dir, "timeline.json"), encoding="utf-8") as f:
        timeline = json.load(f)
    info = probe(video)
    issues = []

    def add(level, where, msg):
        issues.append({"level": level, "where": where, "message": msg})

    total = timeline[-1]["start"] + timeline[-1]["duration"] if timeline else 0
    if info["duration"] is None:
        add("error", "file", "could not read the video duration")
    elif abs(info["duration"] - total) > 1.5:
        add("error", "file", f"MP4 duration ({info['duration']:.1f}s) differs from the timeline ({total:.1f}s)")
    if not info["audio"]:
        add("error", "file", "the video has no audio track")
    log("Checking audio...")
    _check_audio(video, timeline, add)
    cues = _check_subtitles(video, total, add)
    log("Extracting frames...")
    sheets = contact_sheets(_check_frames(video, timeline, frames_dir, add), out)

    score = max(0, 100 - sum(PENALTY[i["level"]] for i in issues))
    report = {"video": video, "info": info, "timeline_duration": total, "score": score, "issues": issues,
              "sheets": sheets, "segments": len(timeline)}
    with open(os.path.join(out, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    md = ["# Video validation", "", f"- File: `{os.path.basename(video)}`",
          f"- Duration: {clock(info['duration'] or 0)} | {info['width']}x{info['height']} | {info['fps']} fps | "
          f"audio: {'yes' if info['audio'] else 'NO'}", f"- Segments: {len(timeline)} | subtitles: {len(cues)}",
          f"- **Automatic score: {score}/100** (the score does not replace reading the sheets)", "", "## Issues", ""]
    if not issues:
        md.append("No automatic issues. Read every sheet anyway.")
    for level in ("error", "warning", "info"):
        md += [f"- **{level.upper()}** {i['where']}: {i['message']}" for i in issues if i["level"] == level]
    md += ["", "## Contact sheets (read all of them)", ""] + [f"- `{s}`" for s in sheets]
    md += ["", "## Visual checklist", ""] + [f"- [ ] {c}" for c in CHECKLIST]
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    return report


def frames_range(video, t0, t1, step, out_dir, width=800):
    """Contact sheet of every frame between t0 and t1, for a close look at a passage."""
    os.makedirs(out_dir, exist_ok=True)
    items, t = [], t0
    while t <= t1 + 1e-6:
        items.append((frame_at(video, t, os.path.join(out_dir, f"t{t:08.2f}.jpg"), width), f"{clock(t)}\n"))
        t += step
    return contact_sheets(items, out_dir, prefix=f"range_{int(t0)}_{int(t1)}", width=width)
