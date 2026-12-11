"""Static checks on script.json before recording: structure, ids, targets, variables, narration and privacy."""
import os
import re

from .browser import DESTRUCTIVE_RE
from .common import VAR_RE, var_name
from .recorder import ACTIONS, TARGETED
from .renderer import INSTRUCTION_LABEL_RE, SHAPES

SCENE_TYPES = {"intro", "outro", "slide", "image", "screen"}
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE_RE = re.compile(r"(?<!\w)\+?\(?\d{2,3}\)?[\s.-]?\d{3,5}[\s.-]?\d{4}(?!\w)")
ID_RE = re.compile(r"(?<!\w)\d{3}[.\s-]?\d{2,3}[.\s-]?\d{3,4}(?:[.\s-]?\d{2})?(?!\w)")
URL_RE = re.compile(r"https?://|www\.|\.(com|org|net|io|gov|edu)\b")
WORDS_PER_SECOND = 2.6


def lint(script, project):
    errors, warnings = [], []
    cfg = project.cfg
    profiles = set((cfg.get("profiles") or {}).keys())
    allowed = {str(x).lower() for x in cfg.get("test_data") or []} | \
              {re.sub(r"\D", "", str(x)) for x in cfg.get("test_data") or [] if re.sub(r"\D", "", str(x))}
    if not isinstance(script, dict) or not isinstance(script.get("scenes"), list) or not script["scenes"]:
        return ["script.json needs {\"title\": ..., \"scenes\": [...]}"], [], 0
    if not script.get("title"):
        warnings.append("script has no \"title\"")
    scenes = script["scenes"]
    if scenes[0].get("type") != "intro":
        warnings.append("the video does not start with an \"intro\" scene")
    if scenes[-1].get("type") != "outro":
        warnings.append("the video does not end with an \"outro\" scene")
    ids, captured, seen_profiles = {}, set(), set()
    seconds = 0.0

    def personal_data(where, text):
        seen = set()
        for rx, kind in ((EMAIL_RE, "email"), (PHONE_RE, "phone number"), (ID_RE, "ID number")):
            for m in rx.finditer(text or ""):
                m = m.group(0)
                if m in seen or m.lower() in allowed or re.sub(r"\D", "", m) in allowed:
                    continue
                seen.add(m)
                warnings.append(f"{where}: possible {kind} (\"{m}\"). Use test data only and list it in "
                                "\"test_data\" in config.json")

    def narration(where, text, lo=4, hi=45):
        nonlocal seconds
        t = (text or "").strip()
        if not t:
            return
        n = len(t.split())
        seconds += n / WORDS_PER_SECOND + 0.8
        if "{{" in t:
            errors.append(f"{where}: narration contains a {{{{placeholder}}}}; the voice would read it")
        if URL_RE.search(t):
            warnings.append(f"{where}: narration reads out an address; say \"the portal's website\" instead")
        if n < lo:
            warnings.append(f"{where}: very short narration ({n} words)")
        if n > hi:
            warnings.append(f"{where}: long narration ({n} words); split it across more steps")
        personal_data(where, t)

    for si, scene in enumerate(scenes):
        kind = scene.get("type")
        where = f"scene {si} ({kind})"
        if kind not in SCENE_TYPES:
            errors.append(f"{where}: invalid type (use {', '.join(sorted(SCENE_TYPES))})")
            continue
        if kind in ("intro", "outro"):
            if not scene.get("title"):
                warnings.append(f"{where}: no title")
            narration(where, scene.get("narration"), 6, 70)
            seconds += 1.5
        elif kind == "slide":
            bullets = scene.get("bullets") or []
            if len(bullets) > 6:
                warnings.append(f"{where}: {len(bullets)} bullets (6 at most is recommended)")
            for b in bullets:
                if len(b) > 70:
                    warnings.append(f"{where}: bullet too long: \"{b[:40]}...\"")
                personal_data(where, b)
            if scene.get("image") and not os.path.exists(project.rel(scene["image"])):
                errors.append(f"{where}: image not found: {scene['image']}")
            narration(where, scene.get("narration"), 6, 70)
            seconds += 1.3
        elif kind == "image":
            if not scene.get("file") or not os.path.exists(project.rel(scene["file"])):
                errors.append(f"{where}: image file not found: {scene.get('file')}")
            narration(where, scene.get("narration"), 6, 70)
            seconds += 1.3
        else:
            profile = scene.get("profile") or ""
            if profiles and profile not in profiles:
                warnings.append(f"{where}: profile \"{profile}\" is not in config.json profiles")
            if profile not in seen_profiles and not scene.get("url"):
                errors.append(f"{where}: the first scene of profile \"{profile}\" needs a \"url\"")
            seen_profiles.add(profile)
            steps = scene.get("steps") or []
            if not steps:
                errors.append(f"{where}: no steps")
            for pi, step in enumerate(steps):
                sid = step.get("id")
                sw = f"{where} step {sid or pi}"
                if not sid:
                    errors.append(f"{sw}: missing \"id\" (stable ids let you re-record only what changed)")
                elif sid in ids:
                    errors.append(f"{sw}: duplicate id (also in {ids[sid]})")
                else:
                    ids[sid] = where
                action = (step.get("action") or "").lower()
                target = step.get("target") or {}
                if action not in ACTIONS:
                    errors.append(f"{sw}: invalid action \"{action}\"")
                if action in TARGETED and not (target.get("css") or target.get("text")):
                    errors.append(f"{sw}: action \"{action}\" needs a \"target\" with \"css\" or \"text\"")
                if action in ("type", "select", "goto", "key") and step.get("value") in (None, ""):
                    errors.append(f"{sw}: action \"{action}\" needs a \"value\"")
                for m in VAR_RE.finditer(str(step.get("value") or "") + str(target.get("css") or "")):
                    if not m.group(1) and m.group(2).lower() not in captured:
                        errors.append(f"{sw}: uses {{{{{m.group(2)}}}}} before any step captures it")
                if action == "type" and not VAR_RE.search(str(step.get("value") or "")):
                    personal_data(sw + " (value)", str(step.get("value")))
                    if re.search(r"password|senha|contrase", str(target), re.I):
                        errors.append(f"{sw}: password written in the script; use \"{{{{env:NAME}}}}\" and the .env file")
                an = step.get("annotate") or {}
                if an and an.get("shape", "none") not in SHAPES:
                    errors.append(f"{sw}: invalid annotation shape \"{an.get('shape')}\" (use {', '.join(SHAPES)})")
                if an.get("label"):
                    if len(an["label"].split()) > 4:
                        warnings.append(f"{sw}: label longer than 4 words")
                    if INSTRUCTION_LABEL_RE.search(an["label"]):
                        errors.append(f"{sw}: label is an internal instruction (\"{an['label']}\"); name the function")
                if action == "click" and not step.get("allow") and not cfg.get("allow_changes") \
                        and DESTRUCTIVE_RE.search(str(target.get("text") or target.get("css") or "")):
                    warnings.append(f"{sw}: this click looks like it saves, sends or deletes; without \"allow\": true "
                                    "it is recorded as point")
                cap = step.get("capture")
                if cap:
                    if not cap.get("name"):
                        errors.append(f"{sw}: \"capture\" without \"name\"")
                    else:
                        captured.add(var_name(cap["name"]))
                if not (step.get("narration") or "").strip():
                    warnings.append(f"{sw}: step without narration (silent and short)")
                narration(sw, step.get("narration"), 3, 45)
                seconds += 0.9
    return errors, warnings, seconds
