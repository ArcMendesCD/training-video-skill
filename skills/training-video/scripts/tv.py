#!/usr/bin/env python3
"""Training video CLI: record a real web app, narrate it, render the video and read it back for review.

Commands: setup, doctor, voices, new, explore, check, record, review, narrate, render, validate, frames,
snapshot, guide, produce, status. Run "tv.py <command> -h" for options."""
import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
HOME = os.environ.get("TRAINING_VIDEO_HOME") or os.path.join(os.path.expanduser("~"), ".training-video")
VENV = os.path.join(HOME, "venv")
VENV_PY = os.path.join(VENV, "Scripts", "python.exe") if os.name == "nt" else os.path.join(VENV, "bin", "python")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def cmd_setup(a):
    if sys.version_info < (3, 10):
        raise SystemExit("Python 3.10 or newer is required (on macOS: python.org installer or \"brew install python\").")
    os.makedirs(HOME, exist_ok=True)
    if a.force and os.path.isdir(VENV):
        import shutil
        shutil.rmtree(VENV)
    if not os.path.exists(VENV_PY):
        print(f"Creating environment in {VENV} ...", flush=True)
        subprocess.check_call([sys.executable, "-m", "venv", VENV])

    def pip(*args):
        subprocess.check_call([VENV_PY, "-m", "pip", "--disable-pip-version-check", "-q", *args])

    pip("install", "--upgrade", "pip")
    print("Installing Python packages ...", flush=True)
    pip("install", "-r", os.path.join(HERE, "requirements.txt"))
    print("Installing Playwright Chromium ...", flush=True)
    subprocess.check_call([VENV_PY, "-m", "playwright", "install", "chromium"])
    env = os.path.join(HOME, ".env")
    if not os.path.exists(env):
        with open(env, "w", encoding="utf-8") as f:
            f.write("# Local secrets for training videos. Never commit this file.\n"
                    "# Reference them in config.json or script.json as {{env:NAME}}.\n"
                    "# APP_USER=...\n# APP_PASSWORD=...\n")
    print(f"\nReady. Secrets file: {env}")


def bootstrap():
    """Re-run this command inside the skill's own environment, creating it on first use."""
    in_venv = os.path.normcase(os.path.abspath(sys.prefix)) == os.path.normcase(os.path.abspath(VENV))
    if in_venv or sys.argv[1:2] in (["setup"], ["-h"], ["--help"], []):
        return
    if not os.path.exists(VENV_PY):
        print("First run: installing the environment (a few minutes, only once)...", flush=True)
        cmd_setup(argparse.Namespace(force=False))
    sys.exit(subprocess.call([VENV_PY, os.path.abspath(__file__), *sys.argv[1:]]))


def _project(path):
    from engine.common import Project, load_env
    load_env()
    return Project(path)


def _script(project):
    from engine.common import read_json
    script = read_json(project.path("script.json"))
    if script is None:
        raise SystemExit(f"script.json not found in {project.dir}")
    return script


def _scene_set(spec):
    if not spec:
        return None
    out = set()
    for part in str(spec).split(","):
        if "-" in part:
            a, b = part.split("-")
            out |= set(range(int(a), int(b) + 1))
        elif part.strip():
            out.add(int(part))
    return out


def _height(project, draft=False):
    return 720 if draft or int(project.cfg.get("resolution") or 1080) < 1080 else 1080


def _latest_video(project):
    out = project.path("out")
    videos = [os.path.join(out, f) for f in os.listdir(out) if f.lower().endswith(".mp4")] if os.path.isdir(out) else []
    if not videos:
        raise SystemExit("No video in out/. Run render first.")
    return max(videos, key=os.path.getmtime)


def cmd_doctor(_a):
    from engine.common import ENV_FILE
    ok = True

    def check(name, good, hint="", optional=False):
        nonlocal ok
        print(f"  {'ok     ' if good else 'missing'}  {name}" + ("" if good else f"  -> {hint}"))
        ok &= bool(good) or optional

    print(f"Python {sys.version.split()[0]} at {sys.prefix}")
    for mod in ("playwright", "PIL", "numpy", "imageio_ffmpeg", "pypdfium2", "edge_tts"):
        try:
            __import__(mod)
            check(f"module {mod}", True)
        except Exception:
            check(f"module {mod}", False, "run: tv.py setup --force")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        for name, kw, optional in (("Playwright Chromium", {}, False), ("Google Chrome", {"channel": "chrome"}, True)):
            try:
                pw.chromium.launch(headless=True, **kw).close()
                check(name, True)
            except Exception:
                check(name, False, "only needed for sites that block automation" if optional else
                      "run: python -m playwright install chromium", optional)
    try:
        from engine.tts import list_voices
        check(f"Edge voices ({len(list_voices())} available)", True)
    except Exception as e:
        check("Edge voices", False, f"needs internet access to speech.platform.bing.com ({str(e)[:60]})")
    check(f"secrets file {ENV_FILE}", os.path.exists(ENV_FILE), "created by setup", optional=True)
    print("\nAll good." if ok else "\nSomething is missing (see above).")


def cmd_voices(a):
    from engine.tts import list_voices
    for v in list_voices(a.locale):
        print(f"{v['ShortName']:42} {v['Gender']:7} {', '.join(v.get('VoiceTag', {}).get('VoicePersonalities', []))}")


def cmd_new(a):
    from engine.common import DEFAULT_CONFIG, write_json
    d = os.path.abspath(a.project)
    if os.path.exists(os.path.join(d, "script.json")):
        raise SystemExit(f"A project already exists in {d}")
    os.makedirs(os.path.join(d, "assets"), exist_ok=True)
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    cfg["title"] = a.title
    cfg["profiles"] = {"User": {"browser": "chromium", "url": a.url or "https://example.com", "keep_session": True}}
    write_json(os.path.join(d, "config.json"), cfg)
    write_json(os.path.join(d, "script.json"), {
        "title": a.title or "Training title",
        "scenes": [
            {"type": "intro", "title": a.title or "Title", "subtitle": "", "narration": ""},
            {"type": "screen", "profile": "User", "section": "First section", "url": a.url or "https://example.com",
             "steps": [{"id": "a01", "action": "point", "target": {"css": "h1"}, "narration": "",
                        "annotate": {"shape": "box"}}]},
            {"type": "outro", "title": "Thank you", "subtitle": "", "narration": ""}]})
    with open(os.path.join(d, "brief.md"), "w", encoding="utf-8") as f:
        f.write(f"# Brief: {a.title}\n\n- Audience:\n- Goal:\n- App and URLs:\n- Profiles and logins:\n"
                "- Test data allowed on screen:\n- What must never appear (blur or hide):\n- Target length:\n"
                "- Narration language and voice:\n- Deliverables:\n")
    print(f"Project created in {d}\n  config.json, script.json, brief.md, assets/")


def cmd_explore(a):
    from playwright.sync_api import sync_playwright

    from engine import browser as B
    from engine import theme
    from engine.common import fill_vars
    from engine.session import Sessions, apply_privacy, locate, privacy_rules, run_waits, save_elements, shot

    project = _project(a.project)
    out = project.path("explore")
    os.makedirs(out, exist_ok=True)
    rules = privacy_rules(project.cfg)
    saved = []
    found = {}

    def capture(page, label):
        n = len([f for f in os.listdir(out) if f.endswith(".md")]) + 1
        name = f"{n:02d}_{re.sub(r'[^0-9a-zA-Z]+', '_', label)[:40]}"
        shot(page, os.path.join(out, name + ".jpg"), rules, 80)
        if a.full_page:
            apply_privacy(page, rules)
            page.screenshot(path=os.path.join(out, name + "_full.jpg"), full_page=True, type="jpeg", quality=70)
        els = save_elements(page, os.path.join(out, name + ".md"))
        saved.append(f"  explore/{name}.jpg + .md ({len(els)} elements)")
        found["theme"] = theme.record(project, a.profile, page)
        logo = theme.save_logo(project, page)
        if logo:
            saved.append(f"  {project.short(logo)} (logo found in the app's header)")

    steps = []
    if a.steps:
        if os.path.exists(a.steps):
            with open(a.steps, encoding="utf-8") as f:
                steps = json.load(f)
        else:
            steps = json.loads(a.steps)
    with sync_playwright() as pw:
        sessions = Sessions(project, pw, 1.0)
        try:
            ctx, page = sessions.page(a.profile)
            url = a.url or ((project.cfg.get("profiles") or {}).get(a.profile) or {}).get("url")
            if url:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                B.settle(page, 1.0)
            for i, s in enumerate(steps):
                run_waits(page, s.get("before"), project.vars, project.log)
                action = (s.get("action") or "click").lower()
                if action == "goto":
                    page.goto(B.resolve_url(page.url, fill_vars(s["value"], project.vars)), wait_until="domcontentloaded")
                elif action == "key":
                    page.keyboard.press(s.get("value") or "Escape")
                elif action == "scroll" and not s.get("target"):
                    page.mouse.wheel(0, float(s.get("value") or 600))
                else:
                    loc, _ = locate(page, s.get("target"), project.vars, 15)
                    if loc is None:
                        print(f"  step {i + 1}: target not found {s.get('target')}; stopping here")
                        break
                    if action == "type":
                        loc.fill(fill_vars(s.get("value"), project.vars))
                        if s.get("enter"):
                            loc.press("Enter")
                    elif action == "select":
                        loc.select_option(label=fill_vars(s.get("value"), project.vars))
                    elif action == "check":
                        loc.check()
                    elif action == "hover":
                        loc.hover()
                    elif action != "point":
                        B.robust_click(loc)
                B.settle(page, 0.7)
                run_waits(page, s.get("after"), project.vars, project.log)
                page = B.newest_page(ctx, page)
                if s.get("snap"):
                    capture(page, s["snap"] if isinstance(s["snap"], str) else f"step{i + 1}")
            capture(page, a.name or a.profile or "page")
            sessions.save_state(a.profile)
        finally:
            sessions.close()
    print("Saved:\n" + "\n".join(saved))
    if theme.uses_theme(project.cfg):
        print(theme.describe(found.get("theme")))


def cmd_check(a):
    from engine.lint import lint
    project = _project(a.project)
    errors, warnings, seconds = lint(_script(project), project)
    for e in errors:
        print(f"ERROR    {e}")
    for w in warnings:
        print(f"WARNING  {w}")
    print(f"\n{len(errors)} error(s), {len(warnings)} warning(s). Estimated length: {seconds / 60:.1f} min")
    if errors:
        sys.exit(1)


def cmd_record(a):
    from playwright.sync_api import sync_playwright

    from engine.recorder import Recorder, review_sheets
    project = _project(a.project)
    script = _script(project)
    if not a.no_check:
        from engine.lint import lint
        errors, _, _ = lint(script, project)
        if errors:
            print("\n".join("ERROR    " + e for e in errors))
            raise SystemExit("Fix the script (tv.py check) before recording.")
    with sync_playwright() as pw:
        recorder = Recorder(project, _height(project) / 720)
        captures, status = recorder.record(pw, script, _scene_set(a.scenes),
                                           a.allow_changes or bool(project.cfg.get("allow_changes")))
    _print_review(project, script, captures, status)
    if a.strict and any(v["status"] == "failed" for v in status.values()):
        sys.exit(2)


def _print_review(project, script, captures, status):
    from engine.recorder import review_sheets
    _, attention = review_sheets(script, captures, status, project.path("review"))
    flagged = {k: v for k, v in status.items() if v["status"] != "ok"}
    print(f"\nRecorded {len(captures)} steps: {len(flagged)} need attention")
    for sid, st in flagged.items():
        print(f"  {st['status'].upper():8} {sid}: {'; '.join(st['messages'])[:160]}")
    if attention:
        print("Read: " + " ".join(project.short(p) for p in attention))
    print(f"(project folder: {project.dir})")


def cmd_review(a):
    from engine.common import read_json
    project = _project(a.project)
    rec = read_json(project.path("recording.json"), {}) or {}
    _print_review(project, _script(project), rec.get("captures") or {}, rec.get("status") or {})


def _narrations(script):
    texts = [s.get("narration") for s in script["scenes"] if s.get("type") != "screen"]
    texts += [st.get("narration") for s in script["scenes"] for st in s.get("steps") or []]
    return [t for t in texts if t]


def cmd_narrate(a):
    from engine.tts import CACHE, Narrator
    project = _project(a.project)
    clips = Narrator(project.cfg.get("voice"), project.log).narrate_many(_narrations(_script(project)))
    total = sum(v["dur"] for v in clips.values() if v)
    print(f"Narration ready: {len(clips)} clips, {total / 60:.1f} min of speech (cache: {CACHE})")


def _music(project):
    from engine.audio import synth_music
    music = project.cfg.get("music")
    if not music:
        return None
    if music == "default":
        path = os.path.join(HOME, "music", "default.wav")
        return path if os.path.exists(path) else synth_music(path)
    return project.rel(music)


def cmd_render(a):
    from engine import theme
    from engine.audio import assemble_narration, mix_final, write_srt
    from engine.common import read_json, write_json
    from engine.recorder import attach
    from engine.renderer import Renderer
    from engine.tts import Narrator
    from engine.validate import frame_at

    project = _project(a.project)
    script = _script(project)
    rec = read_json(project.path("recording.json"), {}) or {}
    missing = attach(script, rec.get("captures") or {})
    if missing:
        msg = f"{len(missing)} step(s) without captures are left out: {', '.join(missing[:15])}"
        if not a.allow_missing:
            raise SystemExit(msg + "\nRecord those scenes or pass --allow-missing.")
        project.log("WARNING " + msg)
    for scene in script["scenes"]:
        if scene.get("type") == "image" and not os.path.exists(project.rel(scene.get("file"))):
            raise SystemExit(f"Image scene file not found: {scene.get('file')}")
    project.log("Generating narration...")
    clips = Narrator(project.cfg.get("voice"), project.log).narrate_many(_narrations(script))
    for scene in script["scenes"]:
        for item in [scene] + list(scene.get("steps") or []):
            if item.get("narration") and (item is not scene or scene.get("type") != "screen"):
                item["_audio"] = clips.get(item["narration"])
    height = _height(project, a.draft)
    colors, _ = theme.resolve(project)
    project.log(f"Colors: brand {colors['brand']}, annotation {colors['annotation']}, panel {colors['panel']}")
    if theme.contrast(theme.rgb(colors["title_text"]), theme.rgb(colors["brand"])) < 3:
        project.log(f"WARNING title_text {colors['title_text']} is hard to read on brand {colors['brand']}")
    R = Renderer(project, height)
    scale = rec.get("scale") or 1.5
    if abs(scale - height / 720) > 1e-6:
        # captures were taken at another resolution: rescale the target boxes
        k = (height / 720) / scale
        for scene in script["scenes"]:
            for step in scene.get("steps") or []:
                cap = step.get("_cap")
                if not cap:
                    continue
                cap = step["_cap"] = json.loads(json.dumps(cap))
                if cap.get("bbox"):
                    cap["bbox"] = [v * k for v in cap["bbox"]]
                for key in ("list", "opt"):
                    if (cap.get("dropdown") or {}).get(key):
                        cap["dropdown"][key] = [v * k for v in cap["dropdown"][key]]
    total = R.build(script)
    write_json(project.path("timeline.json"), R.timeline())
    project.log(f"Rendering {total / 60:.1f} min at {height}p...")
    raw = project.path("video_no_audio.mp4")
    R.render(raw)
    narration = project.path("narration.wav")
    assemble_narration(narration, R.placements, total)
    os.makedirs(project.path("out"), exist_ok=True)
    name = project.out_name() + (" (draft)" if a.draft else "")
    srt = project.path("out", name + ".srt")
    write_srt(srt, R.cues)
    mp4 = project.path("out", name + ".mp4")
    mix_final(raw, narration, _music(project), float(project.cfg.get("music_volume", 0.12)), total, mp4)
    frame_at(mp4, 1.6, project.path("out", name + " - cover.jpg"), 1280)
    for tmp in (raw, narration):
        os.remove(tmp)
    project.log(f"Done: {project.short(mp4)} ({total / 60:.1f} min)")


def cmd_validate(a):
    from engine.validate import validate
    project = _project(a.project)
    report = validate(project.dir, a.video or _latest_video(project), project.log)
    info = report["info"]
    print(f"\nScore {report['score']}/100 | {(info['duration'] or 0) / 60:.1f} min | {info['width']}x{info['height']} | "
          f"audio: {'yes' if info['audio'] else 'NO'}")
    for i in report["issues"]:
        print(f"  {i['level'].upper():8} {i['where']}: {i['message']}")
    print("Read every sheet: " + " ".join(project.short(s) for s in report["sheets"]))


def cmd_frames(a):
    from engine.validate import frames_range
    if os.path.isdir(a.target):
        project = _project(a.target)
        video, out = a.video or _latest_video(project), project.path("validation", "ranges")
    else:
        video, out = a.target, os.path.join(os.path.dirname(os.path.abspath(a.target)), "ranges")
    print("Sheets: " + " ".join(frames_range(video, a.start, a.end, a.step, out, a.width)))


def cmd_snapshot(a):
    """Render a local HTML file to PNG, for image scenes such as message or email mockups."""
    from pathlib import Path

    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": a.width, "height": a.height}, device_scale_factor=2)
        page.goto(Path(a.html).resolve().as_uri())
        page.wait_for_load_state("networkidle")
        target = page.locator(a.selector).first if a.selector else None
        if target:
            target.screenshot(path=a.png)
        else:
            page.screenshot(path=a.png, full_page=True)
        browser.close()
    print(a.png)


def cmd_guide(a):
    from engine.common import read_json
    from engine.guide import build_guide
    from engine.recorder import attach
    project = _project(a.project)
    script = _script(project)
    rec = read_json(project.path("recording.json"), {}) or {}
    attach(script, rec.get("captures") or {})
    height = 1080 if (rec.get("scale") or 1.5) >= 1.5 else 720
    print(f"Guide: {build_guide(project, script, height)}")


def cmd_produce(a):
    """check, record, render and validate, stopping at the first serious problem."""
    cmd_check(a)
    a.no_check, a.strict = True, True
    try:
        cmd_record(a)
    except SystemExit as e:
        if e.code == 2:
            raise SystemExit("Some steps failed: read review/report.md and the sheets, fix the script and record again.")
        raise
    a.allow_missing = False
    cmd_render(a)
    a.video = None
    cmd_validate(a)


def cmd_status(a):
    from engine.common import read_json
    project = _project(a.project)
    script = read_json(project.path("script.json"), {}) or {}
    rec = read_json(project.path("recording.json"), {}) or {}
    status = rec.get("status") or {}
    steps = [st for s in script.get("scenes", []) for st in s.get("steps") or []]
    print(f"Project: {script.get('title')}\nFolder: {project.dir}")
    print(f"Scenes: {len(script.get('scenes', []))} | screen steps: {len(steps)} | "
          f"recorded: {len(rec.get('captures') or {})} | "
          f"failed: {sum(1 for v in status.values() if v.get('status') == 'failed')}")
    for folder in ("explore", "review", "validation", "out"):
        p = project.path(folder)
        print(f"  {folder + '/':12} {len(os.listdir(p)) if os.path.isdir(p) else 0} file(s)")
    report = read_json(project.path("validation", "report.json"))
    if report:
        print(f"Last validation: score {report['score']}/100, {len(report['issues'])} issue(s)")


def main():
    bootstrap()
    p = argparse.ArgumentParser(prog="tv.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_, project=True):
        sp = sub.add_parser(name, help=help_, description=help_)
        if project:
            sp.add_argument("project", help="project folder")
        sp.set_defaults(fn=fn)
        return sp

    add("setup", cmd_setup, "install the environment (venv, packages, Chromium)", False).add_argument(
        "--force", action="store_true", help="rebuild the environment from scratch")
    add("doctor", cmd_doctor, "check the installation", False)
    add("voices", cmd_voices, "list narration voices", False).add_argument(
        "--locale", default="", help="filter by locale, for example en-US or pt-BR")
    sp = add("new", cmd_new, "create a project folder with config.json, script.json and brief.md")
    sp.add_argument("--title", default="")
    sp.add_argument("--url", default="")
    sp = add("explore", cmd_explore, "screenshot a page and list its elements with suggested selectors")
    sp.add_argument("--profile", default="", help="profile from config.json (logs in if configured)")
    sp.add_argument("--url", default="", help="URL to open (default: the profile url)")
    sp.add_argument("--steps", default="", help="JSON file or inline JSON with steps to run before the screenshot")
    sp.add_argument("--name", default="", help="short name for the output files")
    sp.add_argument("--full-page", action="store_true", help="also save a full-page screenshot")
    add("check", cmd_check, "validate script.json before recording")
    for name, fn, help_ in (("record", cmd_record, "record the screen scenes and build review sheets"),
                            ("produce", cmd_produce, "check, record, render and validate in one go")):
        sp = add(name, fn, help_)
        sp.add_argument("--scenes", default="", help="only these scene indexes, for example 3,5-7")
        sp.add_argument("--allow-changes", action="store_true", help="allow clicks that save, send or delete")
        sp.add_argument("--no-check", action="store_true", help="skip the script check")
        sp.add_argument("--strict", action="store_true", help="exit with code 2 when a step fails")
        if name == "produce":
            sp.add_argument("--draft", action="store_true")
    add("review", cmd_review, "rebuild the capture review sheets")
    add("narrate", cmd_narrate, "generate (or reuse from cache) every narration clip")
    sp = add("render", cmd_render, "render the final video (MP4, SRT and cover)")
    sp.add_argument("--draft", action="store_true", help="720p, faster, for a first look")
    sp.add_argument("--allow-missing", action="store_true", help="render even when steps have no captures")
    add("validate", cmd_validate, "read the final video back: contact sheets, audio, subtitles and report").add_argument(
        "--video", default="", help="a specific MP4 (default: the newest in out/)")
    sp = add("frames", cmd_frames, "contact sheet of a time range of the video", False)
    sp.add_argument("target", help="project folder or .mp4 file")
    sp.add_argument("--from", dest="start", type=float, required=True, help="start second")
    sp.add_argument("--to", dest="end", type=float, required=True, help="end second")
    sp.add_argument("--step", type=float, default=0.5)
    sp.add_argument("--width", type=int, default=800)
    sp.add_argument("--video", default="")
    sp = add("snapshot", cmd_snapshot, "render an HTML file to PNG (mockups for image scenes)", False)
    sp.add_argument("html")
    sp.add_argument("png")
    sp.add_argument("--width", type=int, default=900)
    sp.add_argument("--height", type=int, default=600)
    sp.add_argument("--selector", default="", help="capture only this element")
    add("guide", cmd_guide, "write a Markdown step-by-step guide with annotated screenshots")
    add("status", cmd_status, "summary of the project's progress")
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
