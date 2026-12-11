"""Low-level page helpers: element scanning, modals, dropdown replicas, stable waits and robust clicks."""
import os
import re
import sys
import time
import unicodedata
from urllib.parse import urljoin

VIEWPORT = {"width": 1280, "height": 720}

# Clicks whose label matches this are turned into "point" unless the step sets "allow": true.
# The list covers English, Portuguese and Spanish because it is only a safety net.
DESTRUCTIVE_RE = re.compile(
    r"\b(delete|remove|erase|save|submit|send|confirm|finish|approve|publish|pay|buy|purchase|order|register|"
    r"deactivate|disable|block|reset|cancel order|"
    r"excluir|deletar|apagar|remover|salvar|gravar|enviar|confirmar|finalizar|aprovar|publicar|pagar|comprar|"
    r"cadastrar|registrar|concluir|inativar|desativar|bloquear|"
    r"eliminar|borrar|guardar|enviar|confirmar|pagar|comprar)\b",
    re.I,
)

EXTRACT_JS = r"""
() => {
  const sel = 'a[href],button,input:not([type=hidden]),select,textarea,[role=button],[role=link],[role=tab],' +
    '[role=menuitem],[role=option],[role=checkbox],[role=switch],[role=treeitem],[role=combobox],[onclick],' +
    'summary,[contenteditable=true]';
  document.querySelectorAll('[data-tv-id]').forEach(e => e.removeAttribute('data-tv-id'));
  const vw = innerWidth, vh = innerHeight, out = [];
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const seenLabels = new Set();
  // display:contents labels have no box of their own; use their largest visible child instead
  const labelBox = lb => {
    const r = lb.getBoundingClientRect();
    if (r.width * r.height > 0) return [lb, r];
    let best = null, ba = 0;
    for (const c of lb.querySelectorAll('*')) {
      const cr = c.getBoundingClientRect();
      if (cr.width * cr.height > ba && clean(c.innerText)) { best = [c, cr]; ba = cr.width * cr.height; }
    }
    return best;
  };
  let i = 0;
  for (const el of document.querySelectorAll(sel)) {
    // styled radios and checkboxes: the visible target is the label, not the tiny or hidden input
    let viaLabel = null;
    if (el.tagName === 'INPUT' && ['radio', 'checkbox'].includes(el.type)) {
      const ir = el.getBoundingClientRect();
      for (const lb of [...(el.labels || []), el.closest('label')]) {
        if (!lb || !clean(lb.innerText)) continue;
        const box = labelBox(lb);
        if (box && box[1].width * box[1].height > ir.width * ir.height * 1.5) { viaLabel = box[0]; break; }
      }
    }
    if (viaLabel) {
      if (seenLabels.has(viaLabel)) continue;
      seenLabels.add(viaLabel);
    }
    const target = viaLabel || el;
    const r = target.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) continue;
    const st = getComputedStyle(target);
    if (st.visibility === 'hidden' || st.display === 'none' || parseFloat(st.opacity) < 0.05) continue;
    const tag = el.tagName.toLowerCase();
    const isField = ['input', 'select', 'textarea'].includes(tag);
    const label = el.labels && el.labels.length ? clean(el.labels[0].innerText) : '';
    let text;
    if (isField) {
      text = el.getAttribute('aria-label') || label || el.getAttribute('placeholder') || el.getAttribute('title') ||
        el.getAttribute('name') || el.id || '';
      if (['submit', 'button'].includes(el.type)) text = el.value || text;
    } else {
      text = el.getAttribute('aria-label') || el.innerText || el.getAttribute('title') || '';
      if (!clean(text)) {
        const img = el.querySelector('img[alt]');
        text = img ? img.alt : (el.querySelector('svg title')?.textContent || '');
      }
    }
    const item = {
      id: i, tag, type: el.type || el.getAttribute('role') || '', text: clean(text).slice(0, 80),
      inModal: !!el.closest('[data-tv-modal]'),
      checked: ['checkbox', 'radio'].includes(el.type) ? el.checked
        : (el.hasAttribute('aria-checked') ? el.getAttribute('aria-checked') === 'true' : null),
      disabled: !!(el.disabled || el.getAttribute('aria-disabled') === 'true'),
      required: !!(el.required || el.getAttribute('aria-required') === 'true'),
      value: (isField && !['checkbox', 'radio', 'submit', 'button'].includes(el.type) && tag !== 'select')
        ? (el.type === 'password' ? (el.value ? '****' : '') : clean(el.value).slice(0, 40)) : null,
      inView: r.bottom > 0 && r.top < vh && r.right > 0 && r.left < vw,
    };
    if (tag === 'select') {
      item.options = [...el.options].slice(0, 15).map(o => clean(o.text));
      if (!item.text && el.selectedOptions.length) item.text = clean(el.selectedOptions[0].text).slice(0, 80);
    }
    if (viaLabel) { item.text = clean(viaLabel.innerText).slice(0, 80); item.inModal = !!viaLabel.closest('[data-tv-modal]'); }
    target.setAttribute('data-tv-id', i);
    out.push(item);
    if (++i >= 250) break;
  }
  return out;
}
"""

MODAL_JS = r"""
() => {
  document.querySelectorAll('[data-tv-modal]').forEach(e => e.removeAttribute('data-tv-modal'));
  const VW = innerWidth, VH = innerHeight, AREA = VW * VH;
  const vis = el => {
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) < 0.05) return null;
    const r = el.getBoundingClientRect();
    if (r.width < 60 || r.height < 40 || r.bottom <= 0 || r.top >= VH || r.right <= 0 || r.left >= VW) return null;
    return r;
  };
  const textOf = el => (el.innerText || '').replace(/\s+/g, ' ').trim();
  const innerCard = root => {
    let best = null, ba = 0;
    for (const c of root.querySelectorAll('*')) {
      const r = vis(c); if (!r) continue;
      const a = r.width * r.height;
      if (a < AREA * 0.85 && a > AREA * 0.03 && textOf(c).length > 10 && a > ba) { best = [c, r]; ba = a; }
    }
    return best;
  };
  let found = null, fa = 0;
  const sem = 'dialog[open],[role=dialog],[role=alertdialog],[aria-modal=true],.modal.show,.modal.in,.modal-dialog,' +
    '.MuiDialog-paper,.mat-mdc-dialog-container,.mat-dialog-container,.swal2-popup,.ant-modal-content,.el-dialog,' +
    '.p-dialog,.v-dialog,.ReactModal__Content,.chakra-modal__content,.modal-content';
  for (const el of document.querySelectorAll(sem)) {
    let r = vis(el); if (!r) continue;
    let box = el, a = r.width * r.height;
    if (a < AREA * 0.03) continue;
    if (a > AREA * 0.9) { const ic = innerCard(el); if (!ic) continue; [box, r] = ic; a = r.width * r.height; }
    if (a > fa) { found = [box, r]; fa = a; }
  }
  if (!found) {
    // fallback: a fixed layer covering the screen with a card on top of it
    let backdrop = null, bz = -1e9;
    const fixed = [];
    for (const el of document.querySelectorAll('body *')) {
      const st = getComputedStyle(el);
      if (st.position !== 'fixed') continue;
      const r = vis(el); if (!r) continue;
      const z = parseInt(st.zIndex) || 0;
      fixed.push([el, r, z]);
      if (r.width * r.height >= AREA * 0.85 && st.pointerEvents !== 'none' && z >= bz) { backdrop = el; bz = z; }
    }
    if (backdrop) {
      let best = innerCard(backdrop), bestZ = bz;
      for (const [el, r, z] of fixed) {
        const a = r.width * r.height;
        if (el !== backdrop && a < AREA * 0.85 && a > AREA * 0.03 && z >= bestZ && textOf(el).length > 10) {
          best = [el, r]; bestZ = z;
        }
      }
      if (best) found = best;
    }
  }
  if (!found) return null;
  const [box, r] = found;
  box.setAttribute('data-tv-modal', '1');
  return { x: r.x, y: r.y, w: r.width, h: r.height, text: textOf(box).slice(0, 700) };
}
"""

# Native <select> popups are drawn by the OS and never appear in screenshots, so a replica is drawn in the page.
DROPDOWN_OPEN_JS = r"""
({id, value}) => {
  document.getElementById('tv-dd')?.remove();
  const sel = document.querySelector(`[data-tv-id="${id}"]`);
  if (!sel || sel.tagName !== 'SELECT') return null;
  const r = sel.getBoundingClientRect(), cs = getComputedStyle(sel);
  const opts = [...sel.options];
  if (!opts.length) return null;
  const fs = parseFloat(cs.fontSize) || 13;
  const ih = Math.max(20, Math.round(fs * 1.55));
  const below = innerHeight - r.bottom - 6, above = r.top - 6;
  const visible = Math.min(opts.length, 12, Math.max(3, Math.floor(Math.max(below, above) / ih)));
  const down = below >= visible * ih || below >= above;
  const norm = s => (s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim().toLowerCase();
  let target = -1;
  if (value) {
    const v = norm(value);
    target = opts.findIndex(o => norm(o.text) === v || norm(o.value) === v);
    if (target < 0) target = opts.findIndex(o => norm(o.text).includes(v));
  }
  const cur = Math.max(0, sel.selectedIndex);
  const focus = target >= 0 ? target : cur;
  const start = Math.max(0, Math.min(focus - Math.floor(visible / 2), opts.length - visible));
  const scroll = opts.length > visible;
  const dd = document.createElement('div');
  dd.id = 'tv-dd';
  Object.assign(dd.style, {
    position: 'fixed', left: r.left + 'px', minWidth: r.width + 'px', boxSizing: 'border-box',
    top: (down ? r.bottom : r.top - visible * ih - 2) + 'px', height: (visible * ih + 2) + 'px', overflow: 'hidden',
    background: '#fff', border: '1px solid #767676', boxShadow: '0 4px 14px rgba(0,0,0,.28)', borderRadius: '2px',
    zIndex: 2147483647, fontFamily: cs.fontFamily, fontSize: fs + 'px', color: '#000',
    paddingRight: scroll ? '12px' : '0', textAlign: 'left',
  });
  for (let i = start; i < start + visible; i++) {
    const o = opts[i], it = document.createElement('div');
    it.textContent = o.text;
    it.dataset.idx = i;
    it.dataset.c = o.disabled ? '#9a9a9a' : '#000';
    Object.assign(it.style, { height: ih + 'px', lineHeight: ih + 'px', padding: '0 10px', whiteSpace: 'nowrap',
      color: it.dataset.c });
    dd.appendChild(it);
  }
  if (scroll) {
    const track = document.createElement('div'), h = visible * ih;
    Object.assign(track.style, { position: 'absolute', right: '2px', top: '2px', width: '7px', height: (h - 4) + 'px' });
    const thumb = document.createElement('div');
    Object.assign(thumb.style, { position: 'absolute', left: 0, width: '7px', borderRadius: '4px', background: '#c1c1c1',
      height: Math.max(18, (h - 4) * visible / opts.length) + 'px', top: ((h - 4) * start / opts.length) + 'px' });
    track.appendChild(thumb);
    dd.appendChild(track);
  }
  document.body.appendChild(dd);
  const lr = dd.getBoundingClientRect();
  return { target, cur, list: [lr.x, lr.y, lr.width, lr.height] };
}
"""

DROPDOWN_HIGHLIGHT_JS = r"""
(idx) => {
  const dd = document.getElementById('tv-dd');
  if (!dd) return null;
  let box = null;
  for (const it of dd.querySelectorAll('[data-idx]')) {
    const on = +it.dataset.idx === idx;
    it.style.background = on ? '#1967d2' : '';
    it.style.color = on ? '#fff' : it.dataset.c;
    if (on) { const r = it.getBoundingClientRect(); box = [r.x, r.y, r.width, r.height]; }
  }
  return box;
}
"""

CUSTOM_OPTION_JS = r"""
({oid, value, wide}) => {
  const opener = document.querySelector(`[data-tv-id="${oid}"]`) || document.querySelector('[data-tv-opener]');
  document.querySelectorAll('[data-tv-opener]').forEach(e => e !== opener && e.removeAttribute('data-tv-opener'));
  if (opener) opener.setAttribute('data-tv-opener', '1');
  const norm = s => (s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\s+/g, ' ').trim().toLowerCase();
  const v = norm(value);
  // truly visible: on screen and on top at its own position
  const shown = el => {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2 || r.bottom <= 0 || r.top >= innerHeight) return false;
    const h = document.elementFromPoint(Math.min(innerWidth - 1, Math.max(1, r.left + Math.min(r.width / 2, 30))),
                                        Math.min(innerHeight - 1, Math.max(1, r.top + r.height / 2)));
    return !!h && (el === h || el.contains(h) || h.contains(el));
  };
  const roots = [];
  for (const n of [opener, opener && opener.querySelector('[aria-controls],[aria-owns]')]) {
    if (!n) continue;
    for (const a of ['aria-controls', 'aria-owns']) { const id = n.getAttribute(a); const r = id && document.getElementById(id); if (r) roots.push(r); }
  }
  roots.push(...document.querySelectorAll('.select2-results, .select2-dropdown, [role=listbox], .dropdown-menu.show, ' +
    '.choices__list--dropdown, .vs__dropdown-menu, .ant-select-dropdown, .MuiAutocomplete-popper, .MuiMenu-list, ' +
    '.ng-dropdown-panel, .p-dropdown-panel, .chosen-results, .el-select-dropdown, .tt-menu, .ui-autocomplete'));
  let cands = [];
  for (const root of roots) cands.push(...root.querySelectorAll('[role=option],[role=treeitem],li,.option,.item'));
  if (wide && !cands.some(shown)) cands = [...document.querySelectorAll('li,[role=option],[role=treeitem],.option,.item,div,span,a')];
  cands = [...new Set(cands)].filter(el => shown(el) && !(opener && opener.contains(el)) &&
    !/results__message|no-results|loading|searching/.test(String(el.className)) && norm(el.innerText).length > 0 &&
    norm(el.innerText).length < 200);
  const t = el => norm(el.innerText);
  const best = cands.find(el => t(el) === v) || cands.find(el => t(el).startsWith(v)) || cands.find(el => t(el).includes(v));
  if (!best) return null;
  best.setAttribute('data-tv-id', 'opt');
  const r = best.getBoundingClientRect();
  return {id: 'opt', text: best.innerText.trim().slice(0, 80), x: r.x, y: r.y, w: r.width, h: r.height};
}
"""

COOKIE_JS = r"""
() => {
  const accept = /^(accept|accept all|allow all|agree|i agree|got it|ok|continue|close|aceitar|aceito|aceitar todos|concordo|entendi|continuar|fechar|aceptar|acepto)$/i;
  for (const el of document.querySelectorAll('body *')) {
    const st = getComputedStyle(el);
    if (!['fixed', 'sticky'].includes(st.position) || st.display === 'none' || st.visibility === 'hidden') continue;
    const r = el.getBoundingClientRect();
    if (r.width * r.height < 2000 || r.width * r.height > innerWidth * innerHeight * 0.6) continue;
    if (!/cookie|privacy|consent|privacidade|consentimento|privacidad/i.test(el.innerText || '')) continue;
    const btn = [...el.querySelectorAll('button,a,[role=button],input[type=button],input[type=submit]')]
      .find(b => accept.test((b.innerText || b.value || '').replace(/\s+/g, ' ').trim()) && b.getBoundingClientRect().width > 0);
    if (btn) { btn.setAttribute('data-tv-cookie', '1'); return true; }
  }
  return false;
}
"""

ANIMATING_JS = r"""
() => document.getAnimations().some(a => {
  if (a.playState !== 'running') return false;
  const t = a.effect && a.effect.getComputedTiming();
  return !!t && isFinite(t.endTime) && t.endTime < 5000;
})
"""

CAPTCHA_SOLVED_JS = r"""
() => {
  for (const api of [window.grecaptcha && window.grecaptcha.enterprise, window.grecaptcha, window.hcaptcha, window.turnstile]) {
    try { if (api && api.getResponse) return (api.getResponse() || '').length > 20; } catch (e) {}
  }
  return [...document.querySelectorAll('textarea[name="g-recaptcha-response"],textarea[name="h-captcha-response"],' +
                                       'input[name="cf-turnstile-response"]')].some(t => (t.value || '').length > 20);
}
"""

CHECKED_JS = ("el => { const c = ['checkbox', 'radio'].includes(el.type) ? el : (el.control || "
              "(el.closest('label') && el.closest('label').control) || el.querySelector('input[type=checkbox],input[type=radio]'));"
              " return c ? c.checked : (el.hasAttribute('aria-checked') ? el.getAttribute('aria-checked') === 'true' : null); }")

# On Windows the browser window lives off-screen, out of the way but real, so a person can solve a captcha.
# macOS and Linux keep windows on screen, so there the browser runs headless unless TRAINING_VIDEO_HEADED=1.
HEADED = sys.platform == "win32" or os.environ.get("TRAINING_VIDEO_HEADED") == "1"
OFFSCREEN = {"left": -32000, "top": -32000}
LAUNCH_ARGS = ["--window-position=-32000,-32000", "--disable-features=CalculateNativeWinOcclusion",
               "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding"]
# Hide scrollbars and spell-check squiggles, which look like noise in a training video.
CLEAN_PAGE = ("document.addEventListener('DOMContentLoaded', () => { const s = document.createElement('style'); "
              "s.textContent = '::-webkit-scrollbar{width:0!important;height:0!important}'; "
              "(document.head || document.documentElement).appendChild(s); "
              "document.documentElement.spellcheck = false; "
              "document.querySelectorAll('[spellcheck]').forEach(e => e.spellcheck = false); })")


def launch(pw, chrome=False):
    """Launch the browser; "chrome" uses installed Google Chrome without the automation flag.

    Bot-protected sites detect headless browsers, so "chrome" is always headed (visible on macOS and Linux)."""
    if chrome:
        browser = pw.chromium.launch(channel="chrome", headless=False, ignore_default_args=["--enable-automation"],
                                     args=LAUNCH_ARGS + ["--disable-blink-features=AutomationControlled"])
        browser.tv_headed = True
        return browser
    if HEADED:
        try:
            browser = pw.chromium.launch(headless=False, args=LAUNCH_ARGS)
            browser.tv_headed = True
            return browser
        except Exception:
            pass
    browser = pw.chromium.launch(headless=True)
    browser.tv_headed = False
    return browser


def new_context(browser, locale, **kw):
    ctx = browser.new_context(viewport=VIEWPORT, locale=locale, ignore_https_errors=True, **kw)
    ctx.add_init_script(CLEAN_PAGE)
    return ctx


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def scan_page(page):
    """Return (elements, modal or None); marks elements with data-tv-id and the open modal with data-tv-modal."""
    try:
        modal = page.evaluate(MODAL_JS)
    except Exception:
        modal = None
    try:
        els = page.evaluate(EXTRACT_JS)
    except Exception:
        els = []
    return els, modal


def page_text(page, limit=2500):
    try:
        return re.sub(r"\n\s*\n+", "\n", page.evaluate("() => document.body ? document.body.innerText : ''"))[:limit]
    except Exception:
        return ""


def locator_for(page, el_id):
    return page.locator(f'[data-tv-id="{el_id}"]').first


def wait_stable(page, timeout=2.5):
    """Wait for finite animations (modal fade-in, sliding menus) so screenshots never catch them halfway."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if not page.evaluate(ANIMATING_JS):
                return
        except Exception:
            return
        time.sleep(0.15)


def settle(page, extra=0.7):
    # pages that poll or keep sockets open never reach networkidle, so do not wait long for it
    for state, timeout in (("domcontentloaded", 8000), ("networkidle", 2000)):
        try:
            page.wait_for_load_state(state, timeout=timeout)
        except Exception:
            pass
    time.sleep(extra)
    wait_stable(page)


def dismiss_cookie_banner(page):
    try:
        if page.evaluate(COOKIE_JS):
            page.locator("[data-tv-cookie]").first.click(timeout=3000)
            time.sleep(0.5)
            return True
    except Exception:
        pass
    return False


def _set_window(page, bounds):
    try:
        cdp = page.context.new_cdp_session(page)
        wid = cdp.send("Browser.getWindowForTarget")["windowId"]
        cdp.send("Browser.setWindowBounds", {"windowId": wid, "bounds": {"windowState": "normal"}})
        cdp.send("Browser.setWindowBounds", {"windowId": wid, "bounds": bounds})
        cdp.detach()
    except Exception:
        pass


def wait_for_human(page, log, timeout=300):
    """Bring the browser window on screen so a person can solve a captcha, then wait for the solved token."""
    if not getattr(page.context.browser, "tv_headed", False):
        log("  WARNING: a captcha needs a visible browser; set TRAINING_VIDEO_HEADED=1 or use \"browser\": \"chrome\"")
        return False
    _set_window(page, {"left": 80, "top": 40, "width": VIEWPORT["width"] + 18, "height": VIEWPORT["height"] + 90})
    try:
        page.bring_to_front()
    except Exception:
        pass
    log(f"  ACTION NEEDED: solve the captcha in the browser window that just opened (waiting up to {timeout // 60} min)")
    deadline, ok = time.time() + timeout, False
    while time.time() < deadline:
        try:
            ok = bool(page.evaluate(CAPTCHA_SOLVED_JS))
        except Exception:
            ok = False
        if ok:
            break
        time.sleep(1)
    _set_window(page, OFFSCREEN)
    log("  captcha solved" if ok else "  captcha not solved in time")
    return ok


def fill_value(loc, value, timeout=6000):
    """fill() that accepts dd/mm/yyyy or mm/dd/yyyy in date inputs, which require ISO format."""
    kind = ""
    try:
        kind = loc.evaluate("e => (e.type || '').toLowerCase()", timeout=2000)
    except Exception:
        pass
    v = str(value)
    m = re.match(r"^\s*(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\s*$", v)
    if kind in ("date", "datetime-local") and m:
        a, b = int(m.group(1)), int(m.group(2))
        day, month = (b, a) if b > 12 else (a, b)
        v = f"{m.group(3)}-{month:02d}-{day:02d}" + ("T09:00" if kind == "datetime-local" else "")
    loc.fill(v, timeout=timeout)


def is_pdf(page):
    url = (page.url or "").lower().split("?")[0]
    if url.endswith(".pdf"):
        return True
    try:
        return page.evaluate("() => document.contentType") == "application/pdf"
    except Exception:
        return False


def _unusable_tab(p):
    """A new blank tab, a PDF viewer, or a tab that refuses screenshots."""
    if (p.url or "") in ("", "about:blank"):
        try:
            p.wait_for_load_state("domcontentloaded", timeout=3000)
        except Exception:
            pass
        if (p.url or "") in ("", "about:blank"):
            return True
    if is_pdf(p):
        return True
    try:
        p.screenshot(timeout=3000, type="jpeg", quality=10, scale="css")
        return False
    except Exception:
        return True


def newest_page(context, page, events=None):
    """Follow the newest usable tab; close PDF/download tabs and step back if the current tab became a PDF."""
    for p in [p for p in context.pages if not p.is_closed()][1:]:
        if _unusable_tab(p):
            try:
                p.close()
            except Exception:
                pass
            if events is not None:
                events.append("a document or download opened in a new tab and was closed (use after.pdf to show PDFs)")
    pages = [p for p in context.pages if not p.is_closed()]
    cur = pages[-1] if pages else page
    if is_pdf(cur):
        if events is not None:
            events.append("the tab turned into a PDF viewer; went back (use after.pdf to show PDFs)")
        try:
            cur.go_back(timeout=10000)
        except Exception:
            pass
    try:
        cur.bring_to_front()
    except Exception:
        pass
    return cur


def safe_screenshot(page, **kw):
    kw.setdefault("timeout", 12000)
    kw.setdefault("animations", "disabled")
    kw.setdefault("caret", "hide")
    try:
        return page.screenshot(**kw)
    except Exception:
        try:
            page.bring_to_front()
            page.keyboard.press("Escape")
            time.sleep(0.5)
        except Exception:
            pass
        return page.screenshot(**kw)


def robust_click(loc, timeout=5000):
    """Normal click; if something covers the element, force it, and finally click through JavaScript."""
    try:
        loc.click(timeout=timeout)
        return
    except Exception as e:
        if "Timeout" not in str(e) and "intercept" not in str(e):
            raise
    try:
        loc.click(timeout=2000, force=True)
        return
    except Exception:
        pass
    loc.evaluate("el => el.click()", timeout=3000)


def recover(context, url):
    """Close every tab and open a fresh one at url (cookies and login are kept)."""
    for p in list(context.pages):
        try:
            p.close()
        except Exception:
            pass
    page = context.new_page()
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
    except Exception:
        pass
    settle(page)
    return page


def resolve_url(base, url):
    url = (url or "").strip()
    if not url:
        return ""
    return url if re.match(r"^[a-z]+:", url, re.I) else urljoin(base, url)


def _focused_text_input(page):
    try:
        return page.evaluate("() => { const a = document.activeElement; return !!a && ((a.tagName === 'INPUT' && "
                             "!['checkbox','radio','submit','button'].includes(a.type)) || a.isContentEditable); }")
    except Exception:
        return False


def pick_custom_option(page, opener_id, value, timeout_s=3.5):
    """Find an option in an already open custom list (select2, MUI, comboboxes).

    Types the value first when the component opened a search box, as select2 requires."""
    deadline = time.time() + timeout_s
    typed = False
    while True:
        if not typed and _focused_text_input(page):
            try:
                page.keyboard.type(value[:60], delay=30)
                typed = True
                time.sleep(1.0)
            except Exception:
                pass
        try:
            opt = page.evaluate(CUSTOM_OPTION_JS, {"oid": opener_id, "value": value, "wide": time.time() > deadline - 1})
        except Exception:
            opt = None
        if opt:
            return opt
        if not typed:
            # type-ahead only when focus is on the opener itself; stray keys elsewhere can trigger app shortcuts
            try:
                if page.evaluate("() => { const o = document.querySelector('[data-tv-opener]'), a = document.activeElement;"
                                 " return !!(o && a && (o === a || o.contains(a))); }"):
                    page.keyboard.type(value[:60], delay=30)
                    time.sleep(1.0)
            except Exception:
                pass
            typed = True
            continue
        if time.time() > deadline:
            return None
        time.sleep(0.4)


def find_by_text(elements, target_text, kind=None):
    """Best element whose visible text matches target_text; kind is button, field, link or select."""
    t = norm(target_text)
    if not t:
        return None
    best, best_score = None, 0
    for e in elements:
        et = norm(e.get("text", ""))
        ratio = min(len(t), len(et)) / max(1, len(t), len(et))
        score = 0
        if not et:
            pass
        elif et == t:
            score = 10
        elif (et.startswith(t) and (len(t) >= 5 or ratio >= 0.3)) or (t.startswith(et) and len(et) > 2 and ratio >= 0.3):
            score = 6
        elif (t in et or (len(et) > 3 and et in t)) and ratio >= 0.45:
            score = 4
        if not score and e.get("options") and any(norm(o) == t for o in e["options"]):
            score = 5
        if not score:
            continue
        k = norm(kind or "")
        if k == "field" and e["tag"] in ("input", "textarea"):
            score += 2
        elif k == "button" and (e["tag"] == "button" or e.get("type") in ("button", "submit")):
            score += 2
        elif k == "link" and e["tag"] == "a":
            score += 1
        elif k == "select" and e["tag"] == "select":
            score += 2
        if e.get("inView"):
            score += 1
        if e.get("inModal"):
            score += 2
        if score > best_score:
            best, best_score = e, score
    return best


_USER_SEL = "input[type=email]:visible, input[type=text]:visible, input:not([type]):visible, input[type=tel]:visible"


def simple_login(page, user, password):
    """Log in on a user + password form, in one screen or two (user, Next, password)."""
    pwd = page.locator("input[type=password]:visible").first
    if pwd.count() == 0:
        field = page.locator(_USER_SEL).first
        if field.count() == 0:
            return False
        field.fill(user)
        field.press("Enter")
        settle(page, 1.0)
        if page.locator("input[type=password]:visible").count() == 0:
            nxt = page.get_by_role("button", name=re.compile(r"^\s*(next|continue|continuar|pr[oó]ximo|siguiente)\s*$", re.I))
            if nxt.count() == 0:
                return False
            nxt.first.click(timeout=5000)
            settle(page, 1.0)
        pwd = page.locator("input[type=password]:visible").first
        if pwd.count() == 0:
            return False
    else:
        field = page.locator(_USER_SEL).first
        if field.count() == 0:
            return False
        field.fill(user)
    pwd.fill(password)
    pwd.press("Enter")
    settle(page, 1.5)
    return page.locator("input[type=password]:visible").count() == 0
