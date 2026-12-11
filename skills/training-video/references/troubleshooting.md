# Troubleshooting

| symptom | what to do |
|---|---|
| The first run takes minutes | expected: `setup` creates `~/.training-video/venv`, installs packages and Chromium |
| `doctor` reports a missing module | `tv.py setup --force` rebuilds the environment (useful after upgrading Python) |
| "the voice service returned no audio" | the voice name is wrong (check `voices --locale`) or the machine cannot reach `speech.platform.bing.com` |
| The site blocks the browser (bot check, "verify you are human") | set `"browser": "chrome"` on the profile (requires Google Chrome) |
| A captcha on form submit | add `"before": {"human": true}` to the step: the window appears and a person solves it |
| Login does not persist | delete `sessions/<profile>.json` and check `login.logged_in_if` |
| Target not found | `explore` the page again (did the app change?), raise `timeout`, or wait with `before.wait_selector` |
| A click "goes through" a modal | handle the modal first (a spotlight step and a step that closes it) |
| A PDF shows up blank | add `"after": {"pdf": true}` to the click that opens it |
| Content inside an iframe | `target: {"css": "...", "frame": "iframe#id"}` |
| A custom list does not select | `"action": "select"` on the element that opens the list, with `value` set to the exact option text |
| Silent passage in the video | `validate` names the segment; check that the step has narration and render again |
| Rendering is slow | rendering runs in parallel when there is free memory; close heavy apps, or use `--draft` (720p) |
| Low memory while rendering | set `TRAINING_VIDEO_WORKERS=1` to render in a single process (about 0.8 GB) |
| Slides use the wrong colors | set `colors` in the config (see `references/config.md`), or `"default"`; delete `theme.json` and `explore` again to detect them anew |
| Different fonts on Linux or macOS | install Segoe UI, Arial or DejaVu; the renderer uses the first one it finds |
| Corporate proxy | set `HTTPS_PROXY` before `setup` (PyPI and the Playwright CDN) and for the voice service |
