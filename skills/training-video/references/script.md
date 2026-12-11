# `script.json` format

```json
{
  "title": "Booking an exam",
  "subtitle": "Front desk training",
  "scenes": [ ... ]
}
```

The video follows the order of `scenes`. Scene indexes (0, 1, 2...) are the ones used by `record --scenes`.

## Scene types

| type | fields | use |
|---|---|---|
| `intro` | `title`, `subtitle`, `narration` | first scene; shows the logo when `logo` is set in the config |
| `slide` | `title`, `bullets` (up to 6, short), `image` (optional), `narration` | goals, concepts, summary |
| `image` | `file` (PNG or JPG, relative to the project), `title` (optional), `narration` | mockups (messages, emails, receipts), diagrams |
| `screen` | `profile`, `section`, `url`, `steps`, and the options below | a demonstration recorded in the browser |
| `outro` | `title`, `subtitle`, `narration` | last scene |

`screen` options:
- `url`: required in the first scene of each profile. Later scenes of the same profile **continue where the
  previous one stopped** (same session). Set `"open_url": true` to load the URL again.
- `section`: short title shown as a chip in the corner at the start of the scene.
- `new_session: true`: a fresh session for the profile (for example to show the login again).
- `before`: waits or actions before the first step (same format as a step's `before`).
- `blur`, `hide`: privacy rules for this scene only (see `config.md`).
- `dismiss_cookies` (default `true`): accept the cookie banner when the URL opens.

## Step

```json
{
  "id": "a03",
  "action": "type",
  "target": {"css": "#email"},
  "value": "{{env:APP_USER}}",
  "narration": "In the Email field, type the address you registered with.",
  "annotate": {"shape": "box", "label": "Email"},
  "zoom": false,
  "before": {"wait_selector": "#email"},
  "after": {"sleep": 1}
}
```

- `id`: **required and unique**. It ties the step to its captures, so editing only the narration needs no
  re-recording. Use a prefix per scene (`a01`, `b01`) so steps can be inserted without renumbering.
- `action`:

  | action | needs | in the video |
  |---|---|---|
  | `point` | target | the cursor moves to the element and the annotation highlights it; nothing is clicked |
  | `click` / `dblclick` | target | cursor, click ripple and transition to the next screen |
  | `type` | target, value | click and progressive typing; `"enter": true` presses Enter at the end |
  | `select` | target, value | the list opens, the cursor moves to the option and picks it (native or custom lists) |
  | `check` / `uncheck` | target | ticks or unticks (never toggles when already in that state) |
  | `hover` | target | hovers (menus that open on hover) |
  | `scroll` | target **or** value (px) | scrolls to the target, or by N pixels |
  | `goto` | value (URL) | changes page without a cursor |
  | `key` | value (`Escape`, `Enter`, `Tab`...) | presses the key |
  | `none` | nothing | narration only, over the current screen (for example while explaining a PDF) |

- `target`:
  - `{"css": "#id"}`: CSS or a Playwright selector (`button:has-text('Sign in')`, `text=Logout`,
    `... >> nth=0`). **Prefer the selector suggested by `explore`.** Options: `"nth": 2`,
    `"frame": "iframe#content"`, `"timeout": 30000` (ms).
  - `{"text": "Sign in", "kind": "button"}`: find by visible text when there is no stable selector. `kind` is
    `button`, `field`, `link` or `select`.
  - Captured variables work here too: `{"css": "tr:has-text('{{booking_code}}') button"}`.
- `value`: literal text, `{{name}}` (a value captured earlier) or `{{env:NAME}}` (a secret from `.env`).
- `narration`: what the voice says during this step (see `style.md`). Never put `{{...}}` in narration.
- `annotate.shape`: `circle` (buttons, icons), `box` (fields, areas), `arrow` (something small), `underline`
  (text), `spotlight` (darkens everything else), `none`. `label`: up to 4 words naming the function. The renderer
  adapts the shape to the element's geometry when needed.
- `zoom: true`: zoom into the target (small elements, numbers, codes).
- `allow: true`: allow a click that saves, sends or deletes (test environments only).
- `timeout`: seconds for the target to appear (default 12).

### `before` and `after`

| key | effect |
|---|---|
| `sleep` | seconds to wait |
| `wait_text` | regex that must appear in the page text (accepts `{{var}}`); `timeout` in seconds (default 30); `reload: true` reloads while waiting (inboxes); `interval` |
| `wait_gone` | regex that must disappear ("Loading", "Searching") |
| `wait_selector` | selector that must become visible |
| `wait_url` | regex the URL must match |
| `mark` | `{"text": "Chest X-ray", "button": "View", "name": "row"}` tags the "View" button in the table row containing that text with `data-target="row"`, then use `target: {"css": "[data-target=row]"}` |
| `js` | JavaScript to run in the page (last resort) |
| `scroll_top` | scroll back to the top |
| `human` | (`before` only) bring the browser window on screen and wait for a person to solve a captcha |
| `keep_pdf` | (`before` only) keep the PDF shown in the previous step |
| `pdf` | (`after` only) find the PDF that opened (new tab, iframe, embed, blob) and show its first page over the screen; Chromium's PDF viewer never appears in screenshots |

`after` runs **before** the "after" screenshot, so use it to wait for the result of the click.

### `capture` (values generated by the app)

```json
"capture": {"name": "booking_code", "css": "#code"}
"capture": {"name": "otp", "regex": "code:\\s*(\\d{6})", "group": 1}
"capture": {"name": "email", "css": "#mail", "input": true}
```

Reads a value from the screen after the step: from the element `css` (or the whole page text), from a field's
value with `input: true`, trimmed by `regex` and `group`. Use it later as `{{booking_code}}` in `value`,
`target.css` or `wait_text`. `"secret": true` hides the value in the log. Never invent these values.

## Complete example

```json
{
  "title": "Booking an exam",
  "scenes": [
    {"type": "intro", "title": "Booking an exam", "subtitle": "Front desk",
     "narration": "Welcome! In this training you will learn how to book an exam and find the booking later."},
    {"type": "slide", "title": "What you will learn",
     "bullets": ["Fill in the booking", "Keep the booking code", "Find a booking"],
     "narration": "We will fill in the booking, keep the code, and then use it to find the booking."},
    {"type": "screen", "profile": "Staff", "section": "Book", "url": "https://app.example.test/book",
     "steps": [
      {"id": "a01", "action": "type", "target": {"css": "#patient"}, "value": "TEST PATIENT",
       "narration": "In Patient name, type the patient's full name.", "annotate": {"shape": "box"}},
      {"id": "a02", "action": "select", "target": {"css": "#exam"}, "value": "Chest X-ray",
       "narration": "Open the Exam list and choose the exam.", "annotate": {"shape": "box"}},
      {"id": "a03", "action": "click", "target": {"css": "#book"}, "allow": true,
       "after": {"wait_text": "Booking code"}, "capture": {"name": "booking_code", "css": "#code"},
       "narration": "Click Book appointment to save it.", "annotate": {"shape": "circle"}},
      {"id": "a04", "action": "point", "target": {"css": "#result"}, "zoom": true,
       "narration": "Write down the booking code: you will need it to find the booking.",
       "annotate": {"shape": "spotlight"}}
    ]},
    {"type": "image", "file": "assets/email.png", "title": "Confirmation email",
     "narration": "The patient also receives the booking code by email."},
    {"type": "screen", "profile": "Staff", "section": "Find", "steps": [
      {"id": "b01", "action": "type", "target": {"css": "#search"}, "value": "{{booking_code}}",
       "narration": "To find a booking, type its code in the search field.", "annotate": {"shape": "box"}},
      {"id": "b02", "action": "click", "target": {"css": "button:has-text('Search')"},
       "narration": "Then click Search to see the booking.", "annotate": {"shape": "circle"}}
    ]},
    {"type": "outro", "title": "Thank you", "subtitle": "Front desk",
     "narration": "That's it! You can now book exams and find any booking by its code."}
  ]
}
```
