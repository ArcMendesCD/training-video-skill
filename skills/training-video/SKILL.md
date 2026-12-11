---
name: training-video
description: Produce narrated training videos of web applications by recording the real app in a browser (animated cursor, annotations, zoom, subtitles, slides, background music and a neural voice), then read the finished video back frame by frame to validate it, and optionally write a step-by-step guide with annotated screenshots. Use when the user asks for a training video, video tutorial, screencast, walkthrough, onboarding video, "record how to do X in our system", or a how-to guide with screenshots of a web app.
license: Complete terms in LICENSE.txt
---

# Training video

You are the scriptwriter, director and reviewer. The `tv.py` CLI is the crew: it drives a real browser exactly as
your script says, captures every step, narrates, renders the video and hands back **images for you to inspect**.
Nothing reaches the user until you have looked at the frames that matter.

## The CLI

`tv.py` lives in `scripts/` inside this skill's folder (the base path is shown when the skill loads). Call it with
its absolute path, in quotes, and the project folder:

```bash
python "<skill-folder>/scripts/tv.py" <command> <project-folder> [options]
```

Use `python3` on macOS and Linux. The first run installs its environment in `~/.training-video/` (a few minutes,
once). If anything fails, run `doctor`.

| Command | Purpose |
|---|---|
| `new <dir> --title T --url U` | create `config.json`, `script.json`, `brief.md` and `assets/` |
| `voices --locale xx-XX` | list narration voices for a language |
| `explore <dir> --profile P [--steps JSON]` | screenshots and element lists with **suggested selectors**; steps with `"snap": "name"` capture intermediate screens in the same run |
| `produce <dir>` | check, record, render and validate in one call, stopping at the first serious problem |
| `check` / `record [--scenes 3,5-7]` / `render` / `validate` | the same stages one by one, for fixes |
| `frames <dir> --from S --to S` | dense contact sheet of a time range |
| `snapshot <file.html> <file.png> [--selector css]` | render an HTML mockup to PNG for an `image` scene |
| `guide <dir>` | Markdown step-by-step guide with annotated screenshots in `out/guide/` |
| `setup`, `doctor`, `review`, `narrate`, `status` | installation, diagnostics and partial stages |

## Workflow

Work fast and economically: every image you read and every long output costs time. Follow the steps in order.

### 1. Brief (one round of questions)
- If `~/.training-video/context.md` exists, read it: it holds the user's standing rules (test accounts, colors,
  voice, what must never appear).
- Ask everything you cannot discover in **one** message: test account, what to blur, length, language. Credentials
  go in `~/.training-video/.env` and are referenced as `{{env:NAME}}`, never written in files.
- If the system has a login or sensitive data, confirm it is a test, staging or training environment with test data.
- Create the project with `new` (default `training-videos/<yyyymmdd-topic>`) and set `config.json`: profile, login,
  voice for the narration language, blur rules (see `references/config.md` only if you need a field you do not know).

### 2. Explore (one call per profile)
- Run a single `explore` per profile that walks the whole flow, with `"snap": "<name>"` on each step that reaches a
  screen the video will show. Read each screenshot and its element list once.
- Note selectors, modals, loading texts and personal data to blur.
- `explore` also prints the app's detected theme; slides follow it. Keep it unless the user asks for other colors.

### 3. Script
- Read `references/script.md` the first time you write a script in a session, then write `script.json` in one go,
  using the suggested selectors and stable step ids (`a01`, `a02`, `b01`...). Narration style is summarised below;
  `references/style.md` has more.

### 4. Produce
- Run `produce`. It checks the script, records, renders and validates, printing a compact summary.
- **Capture review:** read only the `review/attention_NN.jpg` sheets it lists (steps that failed or warned). If it
  lists none, skip this.
- **Video validation:** read every `validation/sheet_NN.jpg` it lists. Each frame is labelled with time, segment,
  step id and moment (`action` just before an action, `result` just after, `shown` for everything else). Check that
  annotations sit on the element the narration mentions, results are visible, no real personal data is readable,
  no error pages or spinners, and subtitles do not cover the action.
- Treat the printed issues as hints; the frames are the evidence.

### 5. Fix only what is wrong
- Narration or subtitle problem: edit `narration`, then `render` and `validate` (no recording).
- Screen or target problem: fix the step, `record --scenes N` from the first affected scene of that profile (scenes
  of one profile share a session), then `render` and `validate`.
- Validation flags subtitles that are too fast: lower the voice `rate` (for example `"-8%"`) or shorten narration.
- Re-read only the sheets of the stage you re-ran. Stop when there are no errors and the frames look right.

### 6. Deliver
- Run `guide` if a written guide was requested, then polish its Markdown.
- Give the paths in `out/`, the length, what was validated, and anything that could not be shown.

## Narration and annotations in brief
- One to three sentences per step, describing what the screen shows in that step; the screen changes near the end
  of the sentence. Never read URLs, codes or `{{placeholders}}` aloud.
- Shapes: `circle` for buttons and icons, `box` for fields and areas, `spotlight` for a region, `underline` for
  text, `arrow` for something small. Labels at most 4 words. `zoom: true` for small details.
- Start with `intro`, end with `outro`; add a "What you will learn" `slide` for videos over two minutes.

## Rules that never bend
- **Privacy:** only test data appears; anyone else on screen gets a `blur` rule, verified on the frames.
  See `references/privacy.md`.
- **Nothing destructive by accident:** clicks that save, send or delete are recorded as "point" unless the step has
  `"allow": true`, used only in a test environment and with the user's agreement.
- **Never invent screens, values or results.** If something did not work while exploring, it is not in the video.
- **Never deliver without looking at the validation sheets.**

## References (read only when needed)
- `references/script.md`: complete `script.json` format
- `references/config.md`: `config.json` fields
- `references/style.md`: narration and annotation style in depth
- `references/review.md`: what each sign on a sheet means and how to fix it
- `references/privacy.md`, `references/troubleshooting.md`
