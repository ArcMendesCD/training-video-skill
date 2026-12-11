# `config.json`

Created by `new`. Omitted fields use the defaults shown here.

```json
{
  "title": "Booking an exam",
  "resolution": 1080,
  "pace": "normal",
  "subtitles": true,
  "locale": "en-US",
  "colors": {"brand": "#1E3A7A", "secondary": "#0FA596", "annotation": "#FF4D4F",
             "panel": "#EEF2F8", "title_text": "#FFFFFF"},
  "logo": "assets/logo.png",
  "logo_position": "bottom-right",
  "logo_opacity": 0.6,
  "watermark": true,
  "music": "default",
  "music_volume": 0.12,
  "voice": {"name": "en-US-AvaNeural", "rate": "+0%", "pitch": "+0Hz"},
  "allow_changes": false,
  "test_data": ["TEST PATIENT", "000.000.000-00"],
  "blur": [{"css": "td.patient-name", "except": "TEST PATIENT"}],
  "hide": [".promo-banner"],
  "profiles": {
    "Patient": {"browser": "chromium", "url": "https://portal.example.test/login", "keep_session": true},
    "Admin": {
      "url": "https://portal.example.test/admin",
      "login": {
        "url": "https://portal.example.test/admin/login",
        "steps": [
          {"action": "type", "target": {"css": "#user"}, "value": "{{env:ADMIN_USER}}"},
          {"action": "type", "target": {"css": "#password"}, "value": "{{env:ADMIN_PASSWORD}}"},
          {"action": "click", "target": {"css": "button[type=submit]"}}
        ],
        "logged_in_if": "Sign out|Welcome"
      }
    },
    "Inbox": {"browser": "chrome", "url": "https://temp-mail.example/", "keep_session": false}
  }
}
```

## Fields
- `resolution`: 1080 (default) or 720. Captures are taken at the matching scale.
- `pace`: `normal` or `fast` (shorter holds and transitions).
- `locale`: browser language and region, which affects date formats and translated pages.
- `colors`: `brand` (title background, section chip), `secondary` (gradient), `annotation` (circles, boxes,
  arrows), `panel` (slide and image backgrounds), `title_text`.
- `logo`: a PNG (transparent or white background). Shown on the intro and outro, on slides and as a watermark.
  `logo_position`: `top-left`, `top-right`, `bottom-left` or `bottom-right`; the watermark moves to another corner
  when it would cover the highlighted element.
- `music`: `default` (a soft generated loop, royalty free), a path to an audio file, or `""` for none. The music
  ducks automatically under the voice.
- `voice`: Microsoft Edge neural voices, free and with no API key. `name` comes from `voices --locale xx-XX`
  (for example `en-US-AndrewNeural`, `pt-BR-FranciscaNeural`, `es-MX-DaliaNeural`). `rate` and `pitch` adjust the
  delivery (`"+10%"`, `"-2Hz"`). Narration text is sent to Microsoft's speech service, so it must never contain
  personal data. Clips are cached in `~/.training-video/tts-cache`.
- `allow_changes`: `true` allows every click that saves or sends (prefer `"allow": true` per step).
- `test_data`: test values allowed on screen and in the script; `check` does not warn about them.
- `blur` (a list; also allowed per scene and per step):
  - `{"css": "td.patient"}` blurs the elements; `"except": "TEST PATIENT"` (regex) spares those containing it.
  - `{"regex": "\\d{3}-\\d{2}-\\d{4}"}` blurs text nodes and field values that match.
  - `{"text": "Maria"}` blurs that exact text. `"strength"`: blur radius in pixels (default 7).
- `hide`: CSS selectors made invisible in captures (ads, irrelevant notices).

## Profiles
Each profile is a separate browser session with its own cookies.
- `browser`: `chromium` (default, bundled with Playwright) or `chrome` (installed Google Chrome without the
  automation flag, for sites behind bot protection).
- `url`: start page, used by `explore` and to check whether the saved session is still valid.
- `keep_session` (default `true`): keeps cookies in `sessions/<profile>.json` inside the project so you do not log in
  on every recording. **That folder holds a logged-in session: never share or commit it.**
- `login` (optional), performed off camera:
  - `steps` in the same format as script steps, or `{"user": "{{env:X}}", "password": "{{env:Y}}"}` for a plain
    user and password form.
  - `logged_in_if`: regex that confirms the login worked.
  - When logging in is itself part of the training, skip `login` and record it as a `screen` scene.

## Secrets
`~/.training-video/.env` (created by `setup`):

```
ADMIN_USER=test.user
ADMIN_PASSWORD=...
```

Reference them as `{{env:NAME}}`. Passwords typed into password fields show as dots in the video.
