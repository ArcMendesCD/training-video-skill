---
name: training-video
description: Produce narrated training videos of web applications by recording the real app in a browser (animated cursor, annotations, zoom, subtitles, slides, background music and a neural voice), then read the finished video back frame by frame to validate it, and optionally write a step-by-step guide with annotated screenshots. Use when the user asks for a training video, video tutorial, screencast, walkthrough, onboarding video, "record how to do X in our system", or a how-to guide with screenshots of a web app.
license: Complete terms in LICENSE.txt
---

# Training video

You are the scriptwriter, director and reviewer. The `tv.py` CLI is the crew: it drives a real browser exactly as
your script says, captures every step, narrates, renders the video and hands back **images for you to inspect**.
Nothing reaches the user until you have read the review sheets and the validation sheets yourself.

## The CLI

`tv.py` lives in `scripts/` inside this skill's folder (the base path is shown when the skill loads). Always call it
with its absolute path, in quotes:

```bash
python "<skill-folder>/scripts/tv.py" <command> <project-folder> [options]
```

Use `python3` on macOS and Linux. The first run installs its own environment in `~/.training-video/` (a few
minutes, once). If anything fails, run `doctor`.

| Command | Purpose |
|---|---|
| `setup` / `doctor` | install / verify packages, Chromium, Chrome and the voice service |
| `voices [--locale pt-BR]` | list narration voices for a language |
| `new <dir> --title T --url U` | create `config.json`, `script.json`, `brief.md` and `assets/` |
| `explore <dir> --profile P [--url U] [--steps JSON] [--name n]` | screenshot a page plus a list of its elements with **suggested selectors** |
| `check <dir>` | validate the script: structure, ids, targets, variables, narration, privacy; estimates the length |
| `record <dir> [--scenes 3,5-7]` | run the screen scenes and build `review/sheet_NN.jpg` and `review/report.md` |
| `review <dir>` | rebuild the review sheets |
| `narrate <dir>` | generate the voice clips (cached) |
| `render <dir> [--draft]` | MP4, SRT and cover image in `out/` (`--draft` is 720p and faster) |
| `validate <dir>` | **read the final video back**: contact sheets in `validation/`, audio, subtitle and screen checks |
| `frames <dir> --from S --to S [--step 0.5]` | contact sheet of a time range, for a close look |
| `snapshot <file.html> <file.png> [--selector css]` | render an HTML mockup to PNG for an `image` scene |
| `guide <dir>` | Markdown step-by-step guide with annotated screenshots in `out/guide/` |
| `produce <dir>` | check, record, render and validate, stopping at the first serious problem |
| `status <dir>` | where the project stands |

## Workflow

Follow the stages in order. Each one ends with a **gate**; do not move on until it is met.

### 1. Brief
- If `~/.training-video/context.md` exists, read it first. It holds the user's standing rules (test accounts,
  brand colors, voice, what must never appear on screen).
- Establish the audience, goal, app and URLs, profiles and logins, test data that may appear, what must be blurred,
  target length, narration language and deliverables. Ask only what you cannot find out by exploring.
- Create the project with `new` (default location `training-videos/<yyyymmdd-topic>` under the current directory)
  and fill in `brief.md` and `config.json` (see `references/config.md`). Pick a voice for the narration language
  with `voices --locale`.
- Credentials never go in the script or config: use `{{env:NAME}}` and ask the user to add them to
  `~/.training-video/.env`.
- **Gate:** brief filled in, and `explore` of each profile shows the logged-in area.

### 2. Explore
- Run `explore` on every screen of the flow. Read **the screenshot** (`explore/NN_*.jpg`) and the `.md` element list.
- Reach inner screens with `--steps` (same format as script steps).
- Note stable selectors, modals, loading times, texts that confirm each stage, and personal data on screen.
- **Gate:** you have seen, in a screenshot, every screen that will appear in the video.

### 3. Script
- Write `script.json` following `references/script.md` and the style in `references/style.md`.
- Every step has a unique, stable `id` (`a01`, `a02`, `b01`...). Prefer `target.css` with the suggested selector.
- Run `check` until there are no errors, and deal with the warnings.
- If the user wants to approve the script first, show a per-scene summary (narration and action) and wait.
- **Gate:** `check` passes and the estimated length fits the request.

### 4. Record and review the captures
- Run `record`, then **read `review/report.md` and every `review/sheet_NN.jpg`** with the Read tool.
- On each card check that the red outline is on the right element, the "after" image shows the expected result,
  there is no error page, spinner or unexpected modal, and personal data is blurred.
- Fix the script and re-record only what is needed with `--scenes`. Scenes of the same profile continue where the
  previous one stopped, so re-record from the first affected scene of that profile.
- Changed only narration? No need to record again: captures are tied to step ids.
- **Gate:** no step `failed` and every card inspected.

### 5. Render
- `render --draft` for a quick first look (optional), then `render` for the final 1080p video.

### 6. Validate the video
- Run `validate`. Read `validation/report.md` and **every** `validation/sheet_NN.jpg`. Each frame is labelled with
  its time, segment kind, step id and moment (start, action, result).
- Work through the checklist in the report (see `references/review.md`). For a suspicious passage run
  `frames --from --to` and read that sheet.
- Fix (script, then record or render) and validate again until no errors remain.
- **Gate:** zero errors in the report, every sheet read, the visual checklist satisfied.

### 7. Guide (if requested)
- Run `guide`, then read and polish the generated Markdown: tighten wording, add context and tips. It is yours to
  edit. Convert it to another format only if the user asks.

### 8. Deliver
- Give the paths in `out/` (MP4, SRT, cover, guide), the length, and what was validated.
- Say plainly what could not be shown (unavailable screens, clicks turned into "point").

## Rules that never bend
- **Privacy:** only test data appears. Anyone else on screen gets a `blur` rule. Verify it on the sheets. See
  `references/privacy.md`.
- **Nothing destructive by accident:** clicks that save, send or delete are recorded as "point" unless the step has
  `"allow": true`. Use it only in a test environment and with the user's agreement.
- **Narration describes what the screen shows in that step.** If the screen does not show it, change the step,
  not the words.
- **Never invent screens, values or results.** If something did not work while exploring, it is not in the video.
- **Never deliver without reading the sheets.** The automatic score does not replace looking.

## References
- `references/script.md`: complete `script.json` format (scenes, steps, targets, waits, captures, blur)
- `references/style.md`: narration, annotations, pacing and structure
- `references/config.md`: `config.json` (profiles, login, voice, colors, music, blur)
- `references/review.md`: reading the sheets, the checklist and how to fix each problem
- `references/privacy.md`: personal data rules
- `references/troubleshooting.md`: common errors
