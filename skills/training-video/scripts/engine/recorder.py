"""Deterministic recording: runs exactly the steps of the script in a real browser and captures each step
(before, typing frames, after). No model runs here; the script decides targets and waits."""
import math
import os
import re
import time

from PIL import Image, ImageDraw

from . import browser as B
from .common import fill_vars, has_secret, read_json, var_name, write_json
from .renderer import font, wrap
from .session import Sessions, locate, privacy_rules, remove_pdf_overlay, run_waits, shot, show_pdf

ACTIONS = {"point", "click", "dblclick", "type", "select", "check", "uncheck", "hover", "scroll", "goto", "key", "none"}
TARGETED = {"point", "click", "dblclick", "type", "select", "check", "uncheck", "hover"}

CENTER_JS = r"""
e => {
  const r = e.getBoundingClientRect(), H = innerHeight;
  if (r.top < H * 0.15 || r.bottom > H * 0.85) { e.scrollIntoView({block: r.height > H * 0.6 ? 'start' : 'center', inline: 'nearest', behavior: 'instant'}); return true; }
  return false;
}
"""


def step_id(si, pi, step):
    return str(step.get("id") or f"s{si:02d}p{pi:02d}")


def _center(loc):
    try:
        if loc.evaluate(CENTER_JS, timeout=3000):
            time.sleep(0.45)
    except Exception:
        try:
            loc.scroll_into_view_if_needed(timeout=3000)
            time.sleep(0.35)
        except Exception:
            pass


class Recorder:
    def __init__(self, project, scale):
        self.project, self.scale, self.log = project, scale, project.log
        self.cfg = project.cfg
        self.vars = project.vars
        self.cap_dir = project.path("capture")
        os.makedirs(self.cap_dir, exist_ok=True)
        self.status = {}

    def _bbox(self, loc):
        try:
            b = loc.bounding_box()
        except Exception:
            b = None
        return [b["x"] * self.scale, b["y"] * self.scale, b["width"] * self.scale, b["height"] * self.scale] if b else None

    def _scaled(self, box):
        return [v * self.scale for v in box] if box else None

    def _flag(self, sid, msg, level="warning"):
        st = self.status.setdefault(sid, {"status": "ok", "messages": []})
        st["messages"].append(msg)
        if level == "failed" or st["status"] == "ok":
            st["status"] = level
        self.log(f"  {level.upper()} [{sid}] {msg}")

    def _capture_var(self, page, spec, sid):
        name = var_name(spec.get("name"))
        try:
            if spec.get("css"):
                root = page.frame_locator(spec["frame"]) if spec.get("frame") else page
                loc = root.locator(fill_vars(spec["css"], self.vars)).first
                loc.wait_for(state="attached", timeout=float(spec.get("timeout", 15)) * 1000)
                txt = loc.input_value() if spec.get("input") else loc.inner_text()
            else:
                txt = B.page_text(page, 200000)
            if spec.get("regex"):
                m = re.search(spec["regex"], txt, re.I | re.S)
                txt = m.group(int(spec.get("group", 0))) if m else ""
            txt = (txt or "").strip()
        except Exception as e:
            txt = ""
            self._flag(sid, f"capture {name}: {str(e).splitlines()[0][:80]}")
        if txt:
            self.vars[name] = txt
            self.log(f"  captured {name} = {'***' if spec.get('secret') else txt}")
        else:
            self._flag(sid, f"capture: \"{name}\" not found on screen", "failed")

    def run_step(self, ctx, page, scene, step, sid, base, allow):
        rules = privacy_rules(self.cfg, scene, step)
        action = (step.get("action") or "point").lower()
        before = step.get("before") or {}
        if action not in ACTIONS:
            self._flag(sid, f"unknown action \"{action}\"; treated as point")
            action = "point"
        if not before.get("keep_pdf"):
            remove_pdf_overlay(page)
        run_waits(page, before, self.vars, self.log)
        if before.get("human"):
            B.wait_for_human(page, self.log)
        cap = {"action": action, "before": None, "after": None, "typing": [], "bbox": None, "text": ""}
        try:
            value = fill_vars(step.get("value"), self.vars)
        except KeyError as e:
            self._flag(sid, str(e), "failed")
            value = ""
        if "{{" in value:
            self._flag(sid, f"value uses a variable that was never captured: {step.get('value')}", "failed")
            value = ""

        if action == "none" or (action in ("goto", "key", "scroll") and not step.get("target")):
            cap["before"] = shot(page, base + "_a.jpg", rules)
            if action == "none":
                return page, cap
            try:
                if action == "goto":
                    page.goto(B.resolve_url(page.url, value), wait_until="domcontentloaded", timeout=45000)
                    B.settle(page)
                elif action == "key":
                    page.keyboard.press(value or "Escape")
                    time.sleep(0.6)
                else:
                    page.mouse.wheel(0, float(value or 500))
                    time.sleep(0.6)
            except Exception as e:
                self._flag(sid, f"{action} failed: {str(e).splitlines()[0][:100]}", "failed")
            page = self._after(ctx, page, step)
            cap["after"] = shot(page, base + "_b.jpg", rules)
            return page, cap

        loc, text = locate(page, step.get("target"), self.vars, float(step.get("timeout", 12)))
        if loc is None:
            self._flag(sid, f"target not found: {step.get('target')}", "failed")
            cap.update(action="none", before=shot(page, base + "_a.jpg", rules))
            return page, cap
        cap["text"] = text
        if action != "scroll":
            _center(loc)
        cap["bbox"] = self._bbox(loc)
        try:
            _, modal = B.scan_page(page)
            if modal and not loc.evaluate("e => !!e.closest('[data-tv-modal]')"):
                self._flag(sid, f"a modal covers the screen (\"{modal['text'][:50]}\"); handle it first")
        except Exception:
            pass
        cap["before"] = shot(page, base + "_a.jpg", rules)

        if action in ("click", "dblclick", "select", "check") and not (allow or step.get("allow")) \
                and B.DESTRUCTIVE_RE.search(text or ""):
            self._flag(sid, f"\"{text[:40]}\" looks like it saves, sends or deletes; recorded as point "
                            "(set \"allow\": true on the step in a test environment)")
            cap["action"] = "point"
            return page, cap
        if action == "point":
            return page, cap
        try:
            if action == "scroll":
                loc.scroll_into_view_if_needed(timeout=5000)
                time.sleep(0.6)
            elif action in ("click", "dblclick"):
                loc.dblclick(timeout=6000) if action == "dblclick" else B.robust_click(loc)
                cap["action"] = "click"
                B.settle(page)
            elif action == "hover":
                loc.hover(timeout=6000)
                time.sleep(0.7)
            elif action in ("check", "uncheck"):
                cap["action"] = "click"
                try:
                    live = loc.evaluate(B.CHECKED_JS)
                except Exception:
                    live = None
                if live is not None and live == (action == "check"):
                    cap["after"] = cap["before"]
                    return page, cap
                try:
                    loc.check(timeout=4000) if action == "check" else loc.uncheck(timeout=4000)
                except Exception:
                    B.robust_click(loc)
                time.sleep(0.4)
            elif action == "type":
                self._type(page, loc, step, cap, base, value, rules)
            elif action == "select":
                return self._select(ctx, page, loc, step, cap, base, value, rules)
        except Exception as e:
            self._flag(sid, f"{action} on \"{text[:40]}\" failed: {str(e).splitlines()[0][:100]}", "failed")
            cap["action"] = "point"
            return page, cap
        page = self._after(ctx, page, step)
        cap["after"] = shot(page, base + "_b.jpg", rules)
        return page, cap

    def _type(self, page, loc, step, cap, base, value, rules):
        loc.click(timeout=5000)
        kind = loc.evaluate("e => (e.type || '').toLowerCase()")
        if kind in ("date", "datetime-local", "time", "month", "week", "color", "range"):
            B.fill_value(loc, value)
            cap["typing"].append(shot(page, f"{base}_t00.jpg", rules))
        else:
            loc.fill("")
            chunk = max(1, math.ceil(len(value) / 10))
            for i in range(0, len(value), chunk):
                loc.press_sequentially(value[i:i + chunk])
                cap["typing"].append(shot(page, f"{base}_t{len(cap['typing']):02d}.jpg", rules))
        cap["secret"] = has_secret(step.get("value")) or kind == "password"
        if step.get("enter"):
            loc.press("Enter")
            B.settle(page)
        time.sleep(0.3)

    def _after(self, ctx, page, step):
        after = step.get("after") or {}
        run_waits(page, {k: v for k, v in after.items() if k != "pdf"}, self.vars, self.log)
        if after.get("pdf"):
            show_pdf(ctx, page, self.log)
        events = []
        page = B.newest_page(ctx, page, events)
        for ev in events:
            self.log(f"  {ev}")
        return page

    def _select(self, ctx, page, loc, step, cap, base, value, rules):
        cap["action"] = "select"
        if loc.evaluate("e => e.tagName.toLowerCase()") == "select":
            B.scan_page(page)
            el_id = loc.get_attribute("data-tv-id")
            info = None
            if el_id is not None:
                try:
                    info = page.evaluate(B.DROPDOWN_OPEN_JS, {"id": int(el_id), "value": value})
                except Exception:
                    info = None
            if info:
                page.evaluate(B.DROPDOWN_HIGHLIGHT_JS, info["cur"])
                dd = {"open": shot(page, base + "_d1.jpg", rules), "list": self._scaled(info["list"]),
                      "hover": None, "opt": None}
                if info["target"] >= 0:
                    dd["opt"] = self._scaled(page.evaluate(B.DROPDOWN_HIGHLIGHT_JS, info["target"]))
                    dd["hover"] = shot(page, base + "_d2.jpg", rules)
                page.evaluate("() => document.getElementById('tv-dd')?.remove()")
                cap["dropdown"] = dd
                if info["target"] < 0:
                    cap["after"] = dd["open"]
                    return page, cap
                loc.select_option(index=info["target"], timeout=5000)
            else:
                try:
                    loc.select_option(label=value, timeout=5000)
                except Exception:
                    loc.select_option(value, timeout=5000)
            time.sleep(0.5)
        else:
            B.robust_click(loc)
            time.sleep(0.7)
            opened = shot(page, base + "_d1.jpg", rules)
            B.scan_page(page)
            el_id = loc.get_attribute("data-tv-id")
            opt = B.pick_custom_option(page, int(el_id), value) if (value and el_id is not None) else None
            if not opt:
                cap["dropdown"] = {"open": opened, "hover": None, "opt": None, "list": None}
                cap["after"] = opened
                return page, cap
            hover = shot(page, base + "_d2.jpg", rules)
            B.robust_click(B.locator_for(page, opt["id"]))
            B.settle(page, 0.5)
            cap["dropdown"] = {"open": opened, "hover": hover, "list": None,
                               "opt": self._scaled([opt["x"], opt["y"], opt["w"], opt["h"]])}
        page = self._after(ctx, page, step)
        cap["after"] = shot(page, base + "_b.jpg", rules)
        return page, cap

    def record(self, pw, script, only=None, allow=False):
        old = read_json(self.project.path("recording.json"), {}) or {}
        captures = dict(old.get("captures") or {})
        self.status = dict(old.get("status") or {})
        self.vars.update(old.get("vars") or {})
        sessions = Sessions(self.project, pw, self.scale)
        started = set()
        try:
            for si, scene in enumerate(script["scenes"]):
                if scene.get("type") != "screen" or (only is not None and si not in only):
                    continue
                profile = scene.get("profile") or ""
                self.log(f"Scene {si}: {scene.get('section') or scene.get('url')} [{profile}]")
                ctx, page = sessions.page(profile, fresh=bool(scene.get("new_session")))
                url = fill_vars(scene.get("url"), self.vars)
                # scenes of the same profile continue where the previous one stopped, unless open_url is set
                if url and (profile not in started or scene.get("open_url") or page.url in ("", "about:blank")):
                    try:
                        page.goto(url, wait_until="domcontentloaded", timeout=60000)
                    except Exception as e:
                        self.log(f"  warning: could not open {url}: {str(e).splitlines()[0][:100]}")
                    B.settle(page, 1.0)
                    if scene.get("dismiss_cookies", True):
                        B.dismiss_cookie_banner(page)
                    B.wait_stable(page)
                started.add(profile)
                run_waits(page, scene.get("before"), self.vars, self.log)
                for pi, step in enumerate(scene.get("steps") or []):
                    sid = step_id(si, pi, step)
                    self.status[sid] = {"status": "ok", "messages": []}
                    base = os.path.join(self.cap_dir, re.sub(r"\W+", "_", sid))
                    for f in os.listdir(self.cap_dir):
                        if f.startswith(os.path.basename(base) + "_"):
                            os.remove(os.path.join(self.cap_dir, f))
                    try:
                        page, cap = self.run_step(ctx, page, scene, step, sid, base, allow)
                    except Exception as e:
                        self._flag(sid, f"error: {str(e).splitlines()[0][:120]}", "failed")
                        page = B.recover(ctx, page.url)
                        cap = {"action": "none", "before": shot(page, base + "_a.jpg"), "after": None,
                               "typing": [], "bbox": None, "text": ""}
                    captures[sid] = cap
                    if step.get("capture"):
                        self._capture_var(page, step["capture"], sid)
                    sessions.sessions[profile][1] = page
                sessions.save_state(profile)
        finally:
            sessions.close()
            write_json(self.project.path("recording.json"),
                       {"captures": captures, "status": self.status, "vars": self.vars, "scale": self.scale})
        return captures, self.status


def attach(script, captures):
    """Attach captures to the current script by step id, so editing narration never requires re-recording."""
    missing = []
    for si, scene in enumerate(script["scenes"]):
        for pi, step in enumerate(scene.get("steps") or []):
            sid = step_id(si, pi, step)
            cap = captures.get(sid)
            if cap and cap.get("before") and os.path.exists(cap["before"]):
                step["_cap"], step["_id"] = cap, sid
            else:
                missing.append(sid)
    return missing


def review_sheets(script, captures, status, out_dir, per_sheet=6):
    """Before/after cards for every step with the target outlined, grouped into sheets for fast reading."""
    os.makedirs(out_dir, exist_ok=True)
    for f in os.listdir(out_dir):
        if f.endswith(".jpg"):
            os.remove(os.path.join(out_dir, f))
    cards = []
    cw, ch = 760, 338
    f_title, f_txt = font(20, "bold"), font(17)
    colors = {"ok": (22, 140, 80), "warning": (215, 140, 0), "failed": (200, 30, 30)}
    for si, scene in enumerate(script["scenes"]):
        for pi, step in enumerate(scene.get("steps") or []):
            sid = step_id(si, pi, step)
            cap = captures.get(sid)
            if not cap or not cap.get("before"):
                continue
            st = (status.get(sid) or {}).get("status", "ok")
            card = Image.new("RGB", (cw, ch), (250, 251, 253))
            d = ImageDraw.Draw(card)
            d.rectangle([0, 0, cw, 34], fill=colors.get(st, colors["warning"]))
            d.text((10, 17), f"{sid} | scene {si} | {cap['action']} | {st.upper()}", font=f_title, fill="white", anchor="lm")
            after = cap.get("after") or (cap.get("dropdown") or {}).get("hover")
            for k, path in enumerate((cap["before"], after)):
                if not path or not os.path.exists(path):
                    continue
                im = Image.open(path).convert("RGB")
                sx = 372 / im.size[0]
                im = im.resize((372, int(im.size[1] * sx)))
                if k == 0 and cap.get("bbox"):
                    x, y, w, h = [v * sx for v in cap["bbox"]]
                    ImageDraw.Draw(im).rectangle([x - 2, y - 2, x + w + 2, y + h + 2], outline=(255, 0, 0), width=3)
                card.paste(im, (6 + k * 382, 40))
            d.text((380, 145), ">", font=f_title, fill=(90, 90, 90), anchor="mm")
            target = step.get("target") or {}
            d.text((8, 260), f"target: {target.get('css') or target.get('text') or '-'}"[:90], font=f_txt, fill=(60, 60, 60))
            for k, ln in enumerate(wrap(step.get("narration") or "", f_txt, cw - 16)[:3]):
                d.text((8, 282 + k * 19), ln, font=f_txt, fill=(20, 20, 20))
            card.save(os.path.join(out_dir, re.sub(r"\W+", "_", sid) + ".jpg"), quality=85)
            cards.append((card, st != "ok"))

    def save(group, prefix):
        paths = []
        for k in range(0, len(group), per_sheet):
            chunk = group[k:k + per_sheet]
            sheet = Image.new("RGB", (cw * 2 + 30, math.ceil(len(chunk) / 2) * (ch + 10) + 10), (200, 205, 215))
            for i, c in enumerate(chunk):
                sheet.paste(c, (10 + (i % 2) * (cw + 10), 10 + (i // 2) * (ch + 10)))
            paths.append(os.path.join(out_dir, f"{prefix}_{k // per_sheet + 1:02d}.jpg"))
            sheet.save(paths[-1], quality=82)
        return paths

    sheets = save([c for c, _ in cards], "sheet")
    attention = save([c for c, flagged in cards if flagged], "attention")
    lines = ["# Capture review", "", "| step | scene | action | status | notes |", "|---|---|---|---|---|"]
    for si, scene in enumerate(script["scenes"]):
        for pi, step in enumerate(scene.get("steps") or []):
            sid = step_id(si, pi, step)
            st = status.get(sid) or {}
            lines.append(f"| {sid} | {si} | {(captures.get(sid) or {}).get('action', '-')} | "
                         f"{st.get('status', 'not recorded')} | {'; '.join(st.get('messages') or [])[:200]} |")
    lines += ["", "Steps that need attention: " + (", ".join(os.path.basename(s) for s in attention) or "none"),
              "All steps: " + ", ".join(os.path.basename(s) for s in sheets)]
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return sheets, attention
