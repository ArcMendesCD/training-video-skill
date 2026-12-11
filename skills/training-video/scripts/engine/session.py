"""Browser sessions per profile, privacy blur, target lookup, waits, PDF display and element listings."""
import base64
import io
import os
import re
import time

from . import browser as B
from .common import fill_vars, write_json

PRIVACY_JS = r"""
(rules) => {
  document.querySelectorAll('[data-tv-blur]').forEach(e => { e.style.filter = e.dataset.tvBlurOld || ''; e.removeAttribute('data-tv-blur'); });
  document.querySelectorAll('[data-tv-hide]').forEach(e => { e.style.visibility = e.dataset.tvHideOld || ''; e.removeAttribute('data-tv-hide'); });
  let n = 0;
  const blur = (el, px) => {
    if (!el || el.hasAttribute('data-tv-blur') || el === document.body || el === document.documentElement) return;
    el.dataset.tvBlurOld = el.style.filter || '';
    el.style.filter = `blur(${px}px)`;
    el.setAttribute('data-tv-blur', '1');
    n++;
  };
  for (const r of rules) {
    const px = r.strength || 7;
    if (r.hide) {
      for (const el of document.querySelectorAll(r.hide)) {
        el.dataset.tvHideOld = el.style.visibility || '';
        el.style.visibility = 'hidden';
        el.setAttribute('data-tv-hide', '1');
      }
      continue;
    }
    const except = r.except ? new RegExp(r.except, 'i') : null;
    if (r.css) {
      for (const el of document.querySelectorAll(r.css)) {
        if (except && except.test(el.innerText || el.value || '')) continue;
        blur(el, px);
      }
    }
    if (r.regex || r.text) {
      const rx = r.regex ? new RegExp(r.regex, 'i') : null;
      const tx = r.text ? r.text.toLowerCase() : null;
      const hit = s => s && ((rx && rx.test(s)) || (tx && s.toLowerCase().includes(tx))) && !(except && except.test(s));
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      const found = [];
      while (walker.nextNode()) if (hit(walker.currentNode.nodeValue)) found.push(walker.currentNode.parentElement);
      found.forEach(el => blur(el, px));
      for (const el of document.querySelectorAll('input:not([type=hidden]):not([type=password]),textarea'))
        if (hit(el.value || '')) blur(el, px);
    }
  }
  return n;
}
"""

MARK_JS = r"""
({text, button, name}) => {
  // tag with data-target=<name> the button whose label contains <button> inside the smallest "row" containing <text>
  const clean = s => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const t = clean(text), b = clean(button);
  document.querySelectorAll(`[data-target="${name}"]`).forEach(e => e.removeAttribute('data-target'));
  const clickables = [...document.querySelectorAll('button,a,[role=button],input[type=button],input[type=submit]')]
    .filter(e => { const r = e.getBoundingClientRect(); return r.width > 2 && r.height > 2; })
    .filter(e => !b || clean(e.innerText || e.value || e.getAttribute('aria-label') || e.title).includes(b));
  let best = null, bestLen = Infinity;
  for (const c of clickables) {
    for (let p = c.parentElement; p && p !== document.body; p = p.parentElement) {
      const txt = clean(p.innerText);
      if (txt.includes(t)) { if (txt.length < bestLen) { best = c; bestLen = txt.length; } break; }
    }
  }
  if (best) best.setAttribute('data-target', name);
  return !!best;
}
"""

SELECTOR_JS = r"""
() => {
  // a stable CSS or Playwright selector for every element tagged by the element scan
  const esc = s => CSS.escape(s);
  const unique = sel => { try { return document.querySelectorAll(sel).length === 1; } catch (e) { return false; } };
  const generated = s => /\d{4,}|[a-f0-9]{8,}|^(ember|react|mui|ng-|jss|css-)/i.test(s);
  const quote = v => v.replace(/"/g, '\\"');
  const out = {};
  for (const el of document.querySelectorAll('[data-tv-id]')) {
    const tag = el.tagName.toLowerCase();
    let s = null;
    if (el.id && !generated(el.id) && unique('#' + esc(el.id))) s = '#' + esc(el.id);
    if (!s) for (const a of ['name', 'data-testid', 'data-test', 'aria-label', 'placeholder', 'for', 'title']) {
      const v = el.getAttribute(a);
      if (v && v.length < 60 && unique(`${tag}[${a}="${quote(v)}"]`)) { s = `${tag}[${a}="${quote(v)}"]`; break; }
    }
    const href = el.getAttribute('href');
    if (!s && tag === 'a' && href && href.length < 80 && !href.startsWith('javascript') && unique(`a[href="${href}"]`))
      s = `a[href="${href}"]`;
    if (!s) {
      const txt = (el.innerText || el.value || '').replace(/\s+/g, ' ').trim().slice(0, 40);
      if (txt) {
        const same = [...document.querySelectorAll(tag)].filter(e => (e.innerText || e.value || '').replace(/\s+/g, ' ').trim().includes(txt));
        s = `${tag}:has-text("${quote(txt)}")` + (same.length > 1 ? ` >> nth=${same.indexOf(el)}` : '');
      }
    }
    if (!s) s = `${tag} >> nth=${[...document.querySelectorAll(tag)].indexOf(el)}`;
    out[el.getAttribute('data-tv-id')] = s;
  }
  return out;
}
"""

PDF_OVERLAY_ID = "tv-pdf-overlay"


def privacy_rules(cfg, scene=None, step=None):
    rules = list(cfg.get("blur") or [])
    hide = list(cfg.get("hide") or [])
    for src in (scene or {}, step or {}):
        rules += list(src.get("blur") or [])
        hide += list(src.get("hide") or [])
    return [r if isinstance(r, dict) else {"css": r} for r in rules] + [{"hide": css} for css in hide]


def apply_privacy(page, rules):
    if not rules:
        return 0
    try:
        return page.evaluate(PRIVACY_JS, rules)
    except Exception:
        return 0


def shot(page, path, rules=None, quality=92):
    apply_privacy(page, rules)
    B.safe_screenshot(page, path=path, type="jpeg", quality=quality)
    return path


def locate(page, target, variables, timeout=10.0):
    """Return (locator, visible text) for {"css": ...} or {"text": ..., "kind": ...}; (None, "") if it never shows."""
    target = target or {}
    if target.get("timeout"):
        timeout = float(target["timeout"]) / 1000
    if target.get("css"):
        root = page.frame_locator(target["frame"]) if target.get("frame") else page
        loc = root.locator(fill_vars(target["css"], variables))
        loc = loc.nth(int(target["nth"])) if "nth" in target else loc.first
        try:
            loc.wait_for(state="visible", timeout=timeout * 1000)
        except Exception:
            return None, ""
        try:
            txt = (loc.inner_text(timeout=1500) or loc.get_attribute("aria-label") or "").strip()
        except Exception:
            txt = ""
        return loc, re.sub(r"\s+", " ", txt)[:80]
    if target.get("text"):
        text = fill_vars(target["text"], variables)
        end = time.time() + timeout
        while True:
            el = B.find_by_text(B.scan_page(page)[0], text, target.get("kind"))
            if el:
                return B.locator_for(page, el["id"]), el.get("text", "")
            if time.time() > end:
                return None, ""
            time.sleep(0.5)
    return None, ""


def run_waits(page, spec, variables, log):
    """Run a "before" or "after" block: sleep, wait_text, wait_gone, wait_selector, wait_url, mark, js, scroll_top."""
    if not spec:
        return
    timeout = float(spec.get("timeout", 30))
    if spec.get("sleep"):
        time.sleep(float(spec["sleep"]))
    if spec.get("wait_text"):
        rx = re.compile(fill_vars(spec["wait_text"], variables), re.I)
        end = time.time() + timeout
        while not rx.search(B.page_text(page, 200000)):
            if time.time() > end:
                log(f"  warning: text \"{spec['wait_text']}\" did not appear within {timeout:.0f}s")
                break
            if spec.get("reload"):
                try:
                    page.reload(wait_until="domcontentloaded")
                except Exception:
                    pass
            time.sleep(float(spec.get("interval", 2)))
    if spec.get("wait_gone"):
        rx = re.compile(spec["wait_gone"], re.I)
        end = time.time() + timeout
        time.sleep(0.4)
        while rx.search(B.page_text(page, 200000)) and time.time() < end:
            time.sleep(0.5)
    if spec.get("wait_selector"):
        try:
            page.locator(fill_vars(spec["wait_selector"], variables)).first.wait_for(state="visible", timeout=timeout * 1000)
        except Exception:
            log(f"  warning: selector \"{spec['wait_selector']}\" did not appear within {timeout:.0f}s")
    if spec.get("wait_url"):
        try:
            page.wait_for_url(re.compile(spec["wait_url"]), timeout=timeout * 1000)
        except Exception:
            log(f"  warning: URL never matched \"{spec['wait_url']}\"")
    if spec.get("mark"):
        m = spec["mark"]
        args = {"text": fill_vars(m.get("text", ""), variables), "button": m.get("button", ""), "name": m.get("name", "target")}
        if not page.evaluate(MARK_JS, args):
            log(f"  warning: mark found no \"{m.get('button')}\" in the row with \"{m.get('text')}\"")
    if spec.get("js"):
        try:
            page.evaluate(spec["js"])
        except Exception as e:
            log(f"  warning: js failed: {str(e)[:100]}")
    if spec.get("scroll_top"):
        page.evaluate("() => window.scrollTo(0, 0)")
        time.sleep(0.3)
    B.wait_stable(page, 1.5)


def remove_pdf_overlay(page):
    try:
        page.evaluate(f"() => document.getElementById('{PDF_OVERLAY_ID}')?.remove()")
    except Exception:
        pass


def _pdf_bytes(ctx, page):
    for p in [p for p in ctx.pages if not p.is_closed()]:
        if B.is_pdf(p):
            try:
                data = ctx.request.get(p.url).body()
            except Exception:
                data = None
            if p != page:
                p.close()
            if data:
                return data
    src = page.evaluate("""() => { const e = document.querySelector(
        'iframe[src*=".pdf" i],embed[type*=pdf],object[type*=pdf],iframe[src^="blob:"],embed[src^="blob:"],iframe[src*="pdf" i]');
        return e ? (e.src || e.data || '') : ''; }""")
    if not src:
        return None
    if src.startswith(("blob:", "data:")):
        b64 = page.evaluate("""async (u) => { const r = await fetch(u); const b = new Uint8Array(await r.arrayBuffer());
            let s = ''; for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode.apply(null, b.subarray(i, i + 32768));
            return btoa(s); }""", src)
        return base64.b64decode(b64)
    try:
        return ctx.request.get(B.resolve_url(page.url, src)).body()
    except Exception:
        return None


def show_pdf(ctx, page, log, width=1100):
    """Chromium's PDF viewer never shows up in screenshots, so render page one and overlay it on the screen."""
    import pypdfium2 as pdfium

    data = _pdf_bytes(ctx, page)
    if not data or not data.startswith(b"%PDF"):
        log("  warning: pdf: no open PDF found")
        return False
    pdf = pdfium.PdfDocument(data)
    first = pdf[0]
    img = first.render(scale=width / first.get_width()).to_pil().convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    uri = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    page.evaluate("""([id, uri]) => {
        document.getElementById(id)?.remove();
        const o = document.createElement('div'); o.id = id;
        o.style.cssText = 'position:fixed;inset:0;z-index:2147483647;background:rgba(40,44,52,.92);display:flex;' +
          'justify-content:center;align-items:flex-start;overflow:auto;padding:24px 0';
        const i = document.createElement('img'); i.src = uri;
        i.style.cssText = 'width:min(860px,80vw);box-shadow:0 8px 40px rgba(0,0,0,.5);background:#fff';
        o.appendChild(i); document.body.appendChild(o);
    }""", [PDF_OVERLAY_ID, uri])
    time.sleep(0.6)
    log(f"  PDF shown as an image ({len(pdf)} page(s))")
    return True


class Sessions:
    """One browser context per profile, with optional login and saved cookies."""

    def __init__(self, project, pw, scale):
        self.project, self.pw, self.scale, self.log = project, pw, scale, project.log
        self.browsers, self.sessions = {}, {}

    def _browser(self, kind):
        if kind not in self.browsers:
            self.browsers[kind] = B.launch(self.pw, chrome=(kind == "chrome"))
        return self.browsers[kind]

    def state_path(self, profile):
        return self.project.path("sessions", re.sub(r"\W+", "_", profile or "default") + ".json")

    def page(self, profile, fresh=False):
        if profile in self.sessions and not fresh:
            return self.sessions[profile]
        pc = (self.project.cfg.get("profiles") or {}).get(profile) or {}
        state = self.state_path(profile)
        kw = {"device_scale_factor": self.scale}
        if pc.get("keep_session", True) and os.path.exists(state) and not fresh:
            kw["storage_state"] = state
        browser = self._browser((pc.get("browser") or "chromium").lower())
        ctx = B.new_context(browser, self.project.cfg.get("locale") or "en-US", **kw)
        page = ctx.new_page()
        self.sessions[profile] = [ctx, page]
        login = pc.get("login")
        if login and not self._logged_in(page, pc):
            self._login(page, profile, login)
        return self.sessions[profile]

    def _logged_in(self, page, pc):
        check = (pc.get("login") or {}).get("logged_in_if")
        if not check or not pc.get("url"):
            return False
        try:
            page.goto(pc["url"], wait_until="domcontentloaded", timeout=45000)
            B.settle(page, 1.0)
            return bool(re.search(check, B.page_text(page, 100000), re.I))
        except Exception:
            return False

    def _login(self, page, profile, login):
        self.log(f"Logging in profile '{profile}'")
        v = self.project.vars
        if login.get("url"):
            page.goto(fill_vars(login["url"], v), wait_until="domcontentloaded", timeout=45000)
            B.settle(page, 1.0)
        if login.get("steps"):
            for s in login["steps"]:
                run_waits(page, s.get("before"), v, self.log)
                action = (s.get("action") or "click").lower()
                if action == "goto":
                    page.goto(fill_vars(s.get("value"), v), wait_until="domcontentloaded", timeout=45000)
                else:
                    loc, _ = locate(page, s.get("target"), v, 20)
                    if loc is None:
                        raise RuntimeError(f"login of '{profile}': target {s.get('target')} not found")
                    if action == "type":
                        loc.fill(fill_vars(s.get("value"), v))
                        if s.get("enter"):
                            loc.press("Enter")
                    elif action == "select":
                        loc.select_option(label=fill_vars(s.get("value"), v))
                    elif action == "check":
                        loc.check()
                    else:
                        B.robust_click(loc)
                B.settle(page, 0.6)
                run_waits(page, s.get("after"), v, self.log)
        elif not B.simple_login(page, fill_vars(login.get("user"), v), fill_vars(login.get("password"), v)):
            raise RuntimeError(f"login of '{profile}' failed; describe it with login.steps in config.json")
        run_waits(page, login.get("after") or {"sleep": 1}, v, self.log)
        if login.get("logged_in_if") and not re.search(login["logged_in_if"], B.page_text(page, 100000), re.I):
            raise RuntimeError(f"login of '{profile}' not confirmed (text \"{login['logged_in_if']}\" not found)")
        self.save_state(profile)

    def save_state(self, profile):
        if profile not in self.sessions:
            return
        try:
            os.makedirs(os.path.dirname(self.state_path(profile)), exist_ok=True)
            self.sessions[profile][0].storage_state(path=self.state_path(profile))
        except Exception:
            pass

    def close(self):
        for p in list(self.sessions):
            self.save_state(p)
            try:
                self.sessions[p][0].close()
            except Exception:
                pass
        for b in self.browsers.values():
            try:
                b.close()
            except Exception:
                pass


def save_elements(page, path_md):
    """Write the interactive elements with suggested selectors, for writing the script."""
    els, modal = B.scan_page(page)
    try:
        selectors = page.evaluate(SELECTOR_JS)
    except Exception:
        selectors = {}
    lines = [f"# {page.title()}", f"URL: {page.url}", ""]
    if modal:
        lines += [f"**A modal is open and blocks the rest of the page.** Modal text: \"{modal['text'][:400]}\"", ""]
    lines += ["## Interactive elements (id | kind | text | suggested selector | state)", ""]
    for e in els:
        kind = e["tag"] + (f"[{e['type']}]" if e.get("type") else "")
        state = []
        if e.get("checked") is not None:
            state.append("checked" if e["checked"] else "unchecked")
        for k in ("disabled", "required"):
            if e.get(k):
                state.append(k)
        if e.get("inModal"):
            state.append("in modal")
        if not e.get("inView"):
            state.append("off screen")
        if e.get("value"):
            state.append(f"value=\"{e['value']}\"")
        if e.get("options"):
            state.append(f"options={e['options']}")
        lines.append(f"- [{e['id']}] {kind} \"{e['text']}\" -> `{selectors.get(str(e['id']), '')}`"
                     + (f" ({', '.join(state)})" if state else ""))
    lines += ["", "## Page text (start)", "", "```", B.page_text(page, 4000), "```"]
    with open(path_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    write_json(path_md[:-3] + ".json", {"url": page.url, "modal": modal, "elements": els, "selectors": selectors})
    return els
