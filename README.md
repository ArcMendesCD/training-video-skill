# Training Video skill for Claude Code

Turn a request like "make a three-minute training video showing how a receptionist books an exam in our portal"
into a finished, narrated 1080p video, recorded in the real application, with subtitles, a cover image and an
optional written guide. Claude writes the script, directs the recording, and then reads the final video back,
frame by frame, before it hands anything over.

The skill runs entirely inside Claude Code. There is no other language model behind it: Claude makes every
decision, and a small deterministic command-line tool carries those decisions out and reports back with images
that Claude inspects.

> [!WARNING]
> **Record in a simulation environment.** For any system that requires a login or handles personal, financial,
> health or otherwise sensitive data, run the skill only against a test, staging or training environment with
> test accounts and fictitious records, never against production or real user data. The skill really clicks,
> types and submits forms, and its screenshots, recordings and captured values are saved to disk. Blur rules and
> click protection reduce risk but do not replace an isolated environment.

## Contents

- [What you get](#what-you-get)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Usage examples](#usage-examples)
- [The workflow](#the-workflow)
- [Command reference](#command-reference)
- [Project folder](#project-folder)
- [Writing scripts](#writing-scripts)
- [Configuration](#configuration)
- [Voices and languages](#voices-and-languages)
- [How Claude validates the video](#how-claude-validates-the-video)
- [Privacy and safety](#privacy-and-safety)
- [Limitations](#limitations)
- [Troubleshooting](#troubleshooting)
- [Updating and uninstalling](#updating-and-uninstalling)
- [Repository layout](#repository-layout)
- [Contributing](#contributing)
- [Third-party software](#third-party-software)
- [License](#license)

## What you get

For each training video, in the project's `out/` folder:

| File | Description |
|---|---|
| `<title>.mp4` | 1080p, 30 fps, H.264 video with narration and background music |
| `<title>.srt` | subtitles timed to the spoken words |
| `<title> - cover.jpg` | a cover image taken from the opening title |
| `guide/<title>.md` | an optional step-by-step guide with annotated screenshots |

Inside the video:

- **Real recordings, not mockups.** Every screen comes from the live application, driven by Playwright in a real
  Chromium or Chrome browser.
- **An animated cursor** that moves to each element, clicks with a ripple, and types text character by character.
- **Annotations** drawn on the element being discussed: circles, boxes, arrows, underlines and spotlights, with
  optional short labels. The shape adapts to the element's size.
- **Zoom** into small elements, numbers and codes.
- **Open dropdowns.** Native `<select>` popups never appear in screenshots, so the skill draws a faithful replica,
  moves the cursor to the option and picks it. Custom lists (select2, MUI, comboboxes) work too.
- **PDFs on screen.** Chromium's PDF viewer cannot be captured, so the skill renders the first page of the
  opened PDF and shows it over the application.
- **Title, bullet and image slides** that follow the recorded app's own colors, background and font, or your
  brand colors when you set them, with your logo and an optional watermark.
- **Narration** in more than 300 neural voices across dozens of languages, at no cost and with no API key.
- **Subtitles** burned into the video and exported as SRT, moved to the top of the frame when the action is at
  the bottom.
- **Background music** generated on the fly (royalty free) and ducked under the voice.
- **Automatic blur** of personal data before every screenshot, with exceptions for your test records.

## How it works

```
 you            Claude (the skill)                         tv.py (deterministic)
 ---            ------------------                         ---------------------
 request  -->   brief, explore the app             -->     screenshots + element list with selectors
                write script.json                  -->     check: structure, privacy, length estimate
                                                   -->     record: replays every step in a real browser
                read every review sheet            <--     before/after cards for each step
                fix the script, re-record if needed
                                                   -->     render: narration, composition, encoding
                read every validation sheet        <--     frames extracted from the final MP4 + report
                fix and render again until clean
 video    <--   deliver with a summary of what was checked
```

Claude is the scriptwriter, director and reviewer. `tv.py` never makes a judgement call: it does exactly what the
script says and returns evidence. That split keeps recordings reproducible (the same script records the same video)
and keeps quality control where it belongs, in the agent that understands the request.

Two reading passes happen before delivery, sized to keep time and tokens low:

1. **Capture review.** After recording, every step whose capture failed or raised a warning gets a before/after
   card with the target outlined in red, and Claude reads those cards. When every step recorded cleanly there is
   nothing to read, because the final video is checked next anyway.
2. **Video validation.** After rendering, the tool extracts frames from the finished MP4 just before and just
   after every action, plus one frame per slide or pointing step, and checks the audio and subtitles. Claude reads
   every sheet (a 1-2 minute video fits on two) and works through
   a visual checklist. Anything wrong goes back through the fix loop.

## Requirements

| Requirement | Notes |
|---|---|
| Claude Code | CLI, desktop app or IDE extension |
| Operating system | Windows 10 or 11, macOS 12 or newer (Intel or Apple silicon), or Linux |
| Python 3.10 or newer | on Windows, tick "Add python.exe to PATH" in the installer |
| Internet access | to install packages once and to reach the voice service while rendering |
| About 1.5 GB of disk space | Python packages, Chromium and caches |
| Google Chrome (optional) | only for sites that block Playwright's bundled Chromium |

Everything else (Playwright, Chromium, ffmpeg, the voice client) is installed automatically into an isolated
environment in `~/.training-video/` the first time the skill runs. Nothing is installed globally.

### macOS notes

- The Python that ships with macOS is too old. Install 3.10 or newer from [python.org](https://www.python.org/downloads/)
  or with `brew install python`, and use `python3` in every command.
- On Windows the recording browser runs in a real window placed off-screen. macOS does not allow off-screen
  windows, so there the browser runs headless and nothing pops up while recording. The video looks the same.
- Two features need a visible window: solving a captcha by hand (`"human": true`) and profiles with
  `"browser": "chrome"`. For a captcha, start Claude Code with `TRAINING_VIDEO_HEADED=1` set in the environment.
  In both cases a browser window appears on screen during the recording.
- Fonts: macOS already has Arial, which the renderer uses.

## Installation

### Option 1: as a plugin (recommended)

In Claude Code:

```
/plugin marketplace add ArcMendesCD/training-video-skill
/plugin install training-video@training-video
```

Restart Claude Code if the skill does not appear right away. When installed as a plugin, the skill is namespaced
as `training-video:training-video`.

### Option 2: as a personal skill

Clone the repository and copy (or link) the skill folder into your personal skills directory.

macOS and Linux:

```bash
git clone https://github.com/ArcMendesCD/training-video-skill.git
mkdir -p ~/.claude/skills
ln -s "$PWD/training-video-skill/skills/training-video" ~/.claude/skills/training-video
```

Windows PowerShell (a directory junction needs no administrator rights):

```powershell
git clone https://github.com/ArcMendesCD/training-video-skill.git
New-Item -ItemType Directory -Force "$HOME\.claude\skills" | Out-Null
New-Item -ItemType Junction -Path "$HOME\.claude\skills\training-video" -Target "$PWD\training-video-skill\skills\training-video"
```

Linking instead of copying means `git pull` updates the skill in place.

### Option 3: for one project only

Copy `skills/training-video` into `.claude/skills/training-video` inside the project. Everyone who opens that
project in Claude Code gets the skill.

### First run

The first command installs the environment, which takes a few minutes. You can do it up front and confirm
everything works:

```bash
python ~/.claude/skills/training-video/scripts/tv.py setup
python ~/.claude/skills/training-video/scripts/tv.py doctor
```

Use `python3` on macOS and Linux. In Windows PowerShell, write the path as
`"$HOME\.claude\skills\training-video\scripts\tv.py"`. With the plugin install, just ask Claude to "run the
training video doctor".

## Quick start

Ask Claude in plain language:

> Make a training video of the first login to https://portal.example.test for new patients. About three minutes,
> English narration, our brand color is #0B5394, and also write a step-by-step guide.

Claude will ask only what it cannot discover by itself (for example a test account), then explore the portal,
write the script, record, review, render, validate and deliver. You can also drive individual stages:

- "Explore the reports page of the admin profile and tell me what is there."
- "Re-record scene 3 of the onboarding video; the menu changed."
- "Validate the latest render again and show me anything suspicious around 1:20."
- "Write the guide for the booking video."

To try the skill without touching a real system, point it at any public website, for example
"make a 30-second video showing the home page of https://example.com".

## Usage examples

### Signing in and opening a support ticket

[![Preview of the example video](examples/helpdesk-login/preview.gif)](examples/helpdesk-login/helpdesk-login.mp4)

[Watch the full video (MP4, 1080p, 1:18)](examples/helpdesk-login/helpdesk-login.mp4)

This is the prompt that was sent to Claude Code:

> Make a short training video that shows a new employee how to sign in to our Demo Helpdesk at
> http://127.0.0.1:8766 and open a support ticket. Use the test account in my .env (HELPDESK_USER and
> HELPDESK_PASSWORD), blur the names of other employees, use English narration with a male voice, and write a
> step-by-step guide too.

From that prompt, Claude explored the sign-in page and the helpdesk, wrote the script, recorded twelve steps in a
real browser, read the review sheets, rendered the video, read the validation sheets, slowed the voice slightly
after the validation flagged subtitles that were too fast to read, and rendered again. No step was edited by hand.

The narration was written by Claude and the voice was generated automatically by the skill with Microsoft Edge
neural text-to-speech (voice `en-US-AndrewNeural` at -8% rate), on Windows 11. No one recorded any audio.

What the example shows:

- signing in on camera, with the password typed from `.env` and shown only as dots
- other employees' names blurred in the ticket list, while the test account stays readable
- an open dropdown, a radio button, typed text, and a click that is allowed to submit a form
- a value generated by the application (the ticket number) captured and used to find the new row
- signing out at the end

Everything needed to reproduce it is in [examples/helpdesk-login](examples/helpdesk-login): the demo site, the
`config.json` and `script.json` Claude wrote, the subtitles and the generated guide. To run it yourself, serve the
site and point `tv.py` at a copy of the folder:

```bash
cd examples/helpdesk-login/site
python -m http.server 8766 --bind 127.0.0.1
```

Then add `HELPDESK_USER=test.user@company.test` and `HELPDESK_PASSWORD=demo-password` to `~/.training-video/.env`
and run `python tv.py produce <copy-of-examples/helpdesk-login>` in another terminal.

## The workflow

Each stage ends with a gate that Claude must satisfy before moving on.

| Stage | What happens | Gate |
|---|---|---|
| 1. Brief | audience, goal, app, logins, test data, what to blur, length, language, deliverables | logins work in `explore` |
| 2. Explore | screenshots and element lists of every screen in the flow | every screen in the video has been seen |
| 3. Script | `script.json` written and checked | `check` passes, length fits |
| 4. Record | every step replayed and captured; cards of flagged steps read | no failed steps |
| 5. Render | narration, composition and parallel encoding | |
| 6. Validate | frames read back from the MP4, audio and subtitle checks | zero errors, every sheet read |

Stages 4 to 6 run as a single `produce` call. For the 1:18 example video, that call takes about 80 seconds on a
typical laptop.
| 7. Guide | optional Markdown guide with annotated screenshots, polished by Claude | |
| 8. Deliver | file paths, length, what was validated, what could not be shown | |

Re-recording is cheap and targeted. Captures are tied to step ids, so changing only the narration needs no new
recording, and `record --scenes 4-5` redoes just those scenes.

## Command reference

The skill calls `skills/training-video/scripts/tv.py`. You can run it yourself too:

```
python tv.py <command> <project-folder> [options]
```

| Command | Purpose |
|---|---|
| `setup [--force]` | install or rebuild the environment in `~/.training-video/` |
| `doctor` | check packages, browsers and the voice service |
| `voices [--locale xx-XX]` | list narration voices |
| `new <dir> --title T --url U` | create a project with `config.json`, `script.json` and `brief.md` |
| `explore <dir> --profile P [--url U] [--steps JSON] [--name N] [--full-page]` | screenshot pages and list their interactive elements with suggested selectors; steps with `"snap": "name"` capture several screens in one run |
| `check <dir>` | validate the script and estimate its length |
| `record <dir> [--scenes 3,5-7] [--allow-changes] [--strict]` | record the screen scenes and build review sheets |
| `review <dir>` | rebuild the review sheets |
| `narrate <dir>` | generate the narration clips (cached) |
| `render <dir> [--draft] [--allow-missing]` | render the MP4, SRT and cover (`--draft` renders 720p, faster) |
| `validate <dir> [--video file.mp4]` | read the video back and write the validation report and sheets |
| `frames <dir or file.mp4> --from S --to S [--step 0.5]` | contact sheet of a time range |
| `snapshot <file.html> <file.png> [--selector CSS]` | render an HTML mockup to PNG for an image scene |
| `guide <dir>` | write the Markdown guide with annotated screenshots |
| `produce <dir> [--draft]` | check, record, render and validate in one go |
| `status <dir>` | summary of a project |

## Project folder

```
training-videos/20261211-booking/
  brief.md            what was agreed with the user
  config.json         profiles, colors, voice, blur rules
  script.json         scenes and steps
  assets/             logo, mockups, images
  explore/            screenshots and element lists from exploration
  theme.json          the app's colors and font, read during exploration
  capture/            raw screenshots of every step
  review/             review sheets and report after recording
  validation/         frames, sheets and report read back from the final video
  sessions/           saved browser cookies per profile (sensitive, never share)
  recording.json      capture index, step status and captured values
  timeline.json       segment timing used by validation
  out/                the deliverables
```

## Writing scripts

Claude writes the script, but it is plain JSON and easy to read or edit by hand:

```json
{
  "title": "Booking an exam",
  "scenes": [
    {"type": "intro", "title": "Booking an exam", "subtitle": "Front desk",
     "narration": "Welcome! In this training you will learn how to book an exam."},
    {"type": "screen", "profile": "Staff", "section": "Book", "url": "https://app.example.test/book",
     "steps": [
      {"id": "a01", "action": "type", "target": {"css": "#patient"}, "value": "TEST PATIENT",
       "narration": "In Patient name, type the patient's full name.", "annotate": {"shape": "box"}},
      {"id": "a02", "action": "click", "target": {"css": "#book"}, "allow": true,
       "after": {"wait_text": "Booking code"}, "capture": {"name": "booking_code", "css": "#code"},
       "narration": "Click Book appointment to save it.", "annotate": {"shape": "circle"}}
    ]},
    {"type": "outro", "title": "Thank you", "narration": "That's it! You can now book exams."}
  ]
}
```

Scene types are `intro`, `slide`, `image`, `screen` and `outro`. Step actions are `point`, `click`, `dblclick`,
`type`, `select`, `check`, `uncheck`, `hover`, `scroll`, `goto`, `key` and `none`. Steps can wait for text,
selectors or URLs, capture values generated by the application (a booking code, a one-time password) and reuse
them later as `{{name}}`, and read secrets as `{{env:NAME}}`.

The complete format is in [skills/training-video/references/script.md](skills/training-video/references/script.md),
and the narration and annotation style guide is in
[skills/training-video/references/style.md](skills/training-video/references/style.md).

## Configuration

`config.json` sets the look and behavior of a project: resolution, pace, colors (by default taken from the app
being recorded), logo and watermark,
music, voice, browser locale, test data, blur and hide rules, and one or more **profiles**. Each profile is a
separate browser session (for example "Patient" and "Administrator"), with an optional off-camera login and saved
cookies so you do not log in on every recording.

Secrets never go in project files. Put them in `~/.training-video/.env`:

```
ADMIN_USER=test.user
ADMIN_PASSWORD=...
```

and reference them as `{{env:ADMIN_USER}}`. Passwords typed into password fields appear as dots in the video.

Standing preferences that apply to every video (your test accounts, brand colors, preferred voice, things that
must never appear on screen) can go in `~/.training-video/context.md`. Claude reads it at the start of each new
project.

Full reference: [skills/training-video/references/config.md](skills/training-video/references/config.md).

## Voices and languages

Narration uses Microsoft Edge's neural voices through the open-source `edge-tts` client. They are free, need no
account or API key, and cover more than 300 voices in dozens of languages and regional variants. Claude writes the
narration in your audience's language and picks a matching voice:

```bash
python tv.py voices --locale en-GB
python tv.py voices --locale pt-BR
```

Set the voice in `config.json` with `"voice": {"name": "en-GB-SoniaNeural", "rate": "+5%"}`. Each clip is
cached by text and voice in `~/.training-video/tts-cache`, so re-rendering after small edits only synthesizes
the sentences that changed. Word-level timestamps from the voice service drive the subtitle timing.

## How Claude validates the video

`validate` works on the finished MP4, exactly what a viewer will see:

- **Frames.** For every action it extracts the frame just before and just after it, and one frame for every slide
  or pointing step. Frames are laid out twelve per sheet, each labelled with its time, segment, step id,
  moment and narration. Claude reads every sheet.
- **Audio.** Checks that every narrated segment is actually audible, that the voice level is in range, and that
  there is no clipping or long total silence.
- **Subtitles.** Flags cues that are too fast to read, overlap, or run past the end.
- **Screens.** Flags black frames, blank pages and clicks that caused no visible change.
- **File.** Confirms the duration matches the timeline and that an audio track exists.

The report gives an automatic score, but the score is a hint. Delivery depends on Claude reading the sheets and
passing a visual checklist: annotations on the right element at the right moment, no readable personal data, no
error pages or spinners, a visible result for every click, readable subtitles that do not cover the action, and
an intro and outro that match what was shown. For a close look at a passage, `frames --from 61 --to 66` produces
a dense sheet of that range.

## Privacy and safety

The skill was built for regulated environments such as hospitals, where training material must never expose
real people.

> [!IMPORTANT]
> The safeguards below are a second line of defense. The first is where you record: for systems with a login or
> with sensitive data, use a simulation environment (test, staging or training) with test accounts and fictitious
> records, with no access to real user data.

- **Blur before capture.** Blur rules (by CSS selector, regex or text, with exceptions for test records) are
  applied in the browser before every screenshot, so even the raw captures are clean. Claude verifies the blur on
  both review passes.
- **Test data only.** `check` warns about emails, phone numbers and ID-like numbers in narration and typed values
  unless they are listed as test data.
- **No accidental changes.** Clicks on buttons that look like they save, send, delete or pay are recorded as
  "point" (the cursor shows the button but does not click) unless the step explicitly allows it.
- **Secrets stay local.** Credentials live in `~/.training-video/.env`; saved sessions live in the project's
  `sessions/` folder, which is excluded by `.gitignore`.
- **What leaves your machine.** Only the narration text, which is sent to Microsoft's speech service, and the
  normal traffic between the browser and the application being recorded. Screenshots, recordings and videos stay
  on your computer. Never put personal data in narration.

Details: [skills/training-video/references/privacy.md](skills/training-video/references/privacy.md).

## Limitations

- **The voice service is not an official API.** `edge-tts` uses the same online service as the Read Aloud feature
  of Microsoft Edge. It has worked reliably for years, but Microsoft could change or restrict it, and its terms of
  use apply. Rendering needs internet access for any narration that is not already cached.
- **Captchas are not automated.** When a form requires one, the step can pause, show the browser window, and wait
  for a person to solve it.
- **Bot protection.** Some sites block Playwright's bundled Chromium; the `chrome` browser option helps in most
  cases but not all.
- **Only what a browser can show.** Desktop applications, native dialogs and mobile apps are out of scope. Use
  an image scene with an HTML mockup to explain things that cannot be recorded, such as a text message.
- **Rendering speed.** Rendering runs in up to four parallel processes, limited by free memory (about 0.7 GB
  each). On a typical laptop a 1080p video renders in roughly half to three quarters of its length. Set
  `TRAINING_VIDEO_WORKERS=1` on machines with little free memory.
- **Fonts.** The renderer uses Segoe UI, Arial or DejaVu Sans, whichever is installed first.
- **Tested platforms.** Development and the example video were done on Windows 11. macOS and Linux use the same
  code paths except for the browser window (see the macOS notes); report any platform issue through GitHub issues.

## Troubleshooting

| Symptom | What to do |
|---|---|
| `doctor` reports a missing module | `tv.py setup --force` rebuilds the environment |
| "the voice service returned no audio" | check the voice name with `voices`, and that `speech.platform.bing.com` is reachable |
| The site shows a bot check | set `"browser": "chrome"` on the profile |
| Target not found | explore the page again; the app may have changed |
| A PDF shows up blank | add `"after": {"pdf": true}` to the click that opens it |
| Behind a corporate proxy | set `HTTPS_PROXY` before running `setup` |
| PowerShell blocks scripts | not an issue: the skill runs Python directly and needs no PowerShell scripts |

More in [skills/training-video/references/troubleshooting.md](skills/training-video/references/troubleshooting.md).

## Updating and uninstalling

- Plugin: `/plugin marketplace update training-video`; remove with `/plugin uninstall training-video@training-video`.
- Personal skill: `git pull` in the cloned repository (with a link) or copy the folder again.
- Environment: delete `~/.training-video/` to remove the Python environment, caches and secrets file. The next run
  recreates it.

## Repository layout

```
.claude-plugin/
  marketplace.json        marketplace manifest, so the repository can be added with /plugin
examples/helpdesk-login/  the example video, its script, config, guide and demo site
skills/training-video/
  SKILL.md                instructions Claude follows: workflow, gates and rules
  LICENSE.txt
  references/             script format, style, config, review, privacy, troubleshooting
  scripts/
    tv.py                 command-line entry point; bootstraps its own environment
    requirements.txt
    engine/
      browser.py          page scanning, modals, dropdown replicas, robust clicks
      session.py          profiles, login, privacy blur, waits, PDF display
      recorder.py         replays the script and captures every step; review sheets
      lint.py             static checks on the script
      tts.py              narration and caching
      audio.py            subtitle timing, narration track, music, final mix
      renderer.py         frame composition and encoding
      validate.py         reads the final video back: frames, audio, subtitles
      guide.py            Markdown guide with annotated screenshots
```

## Contributing

This project has a single maintainer and does not accept pull requests. Bug reports and suggestions are welcome
through GitHub issues. You are free to fork it under the terms of the license.

## Third-party software

The environment installed by `setup` includes, among others:

| Package | License |
|---|---|
| [Playwright for Python](https://github.com/microsoft/playwright-python) | Apache 2.0 |
| [Pillow](https://github.com/python-pillow/Pillow) | MIT-CMU (HPND) |
| [NumPy](https://numpy.org) | BSD 3-Clause |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) | BSD 2-Clause (bundles an FFmpeg binary, LGPL/GPL) |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | Apache 2.0 or BSD 3-Clause |
| [edge-tts](https://github.com/rany2/edge-tts) | LGPL 3.0 |

These packages are downloaded from PyPI at install time and are not distributed with this repository.

## License

[MIT](LICENSE). You may use, modify and redistribute this skill, including commercially, as long as the copyright
notice is kept.
