# Review: captures and the final video

There are two reading passes. Both are mandatory.

## 1. After `record`: `review/`
- `report.md`: one row per step with status `ok`, `warning` or `failed` and the reason.
- `attention_NN.jpg`: cards of the steps that failed or warned; these are the ones to read. `sheet_NN.jpg` has
  every step, for a closer look when needed. Six cards per sheet. Each card shows a colored bar (green ok, orange warning, red failed), the
  **before** screen with the target outlined in red, the **after** screen, the target used and the narration.
- Larger single cards are in `review/<id>.jpg`, and the raw screenshots are in `capture/`.

What to look for on each card:

| sign | likely cause | fix |
|---|---|---|
| red outline on the wrong element | the selector matches something else | a more specific selector (`#id`, `:has-text`, `nth`) |
| "after" identical to "before" on a click | slow load, a missed click, or a modal in front | `after.wait_text` or `wait_gone`; close the modal first |
| "after" shows "Loading..." | captured before it finished | `after.wait_gone: "Loading"` |
| error or login page | expired session or wrong URL | check the profile and login; delete `sessions/<profile>.json` |
| someone else's name or ID is readable | a blur rule is missing | `blur` in the config, scene or step |
| warning "a modal covers the screen" | modal not handled | a step that explains it (spotlight) and one that closes it |
| warning "looks like it saves, sends or deletes" | click protection | `"allow": true`, only in a test environment and agreed with the user |

## 2. After `render`: `validate`
The command reads the final MP4, not the captures. It extracts frames at the key moments of every segment and
analyses the audio track and the subtitles.

- `validation/report.md`: automatic score, issues (`ERROR`, `WARNING`, `INFO`), list of sheets and the checklist.
- `validation/sheet_NN.jpg`: twelve frames per sheet. Each caption reads
  `#segment time Kind [id] action | moment` followed by the start of the narration. Moments: `action`
  (just before the click or typing), `result` (just after), `shown` (slides, images and pointing steps).
- `validation/frames/`: the individual frames. For a close look: `frames <dir> --from 61 --to 66`.

Automatic checks: MP4 duration against the timeline, audio track present, audible narration in every segment,
voice too quiet or too loud, clipping, long total silence, subtitles too fast (over 21 characters per second) or
overlapping, black frames, blank pages, clicks with no visible change, and steps that stay too long on one screen.

### Visual checklist (read every sheet)
- [ ] Every annotation sits on the element the narration mentions, while it mentions it.
- [ ] No real personal data is readable.
- [ ] No error page, spinner, blank page or unexpected modal.
- [ ] Every click's "result" frame shows the expected outcome.
- [ ] Subtitles are readable and never cover the highlighted element (the renderer moves them to the top when the
      focus is at the bottom).
- [ ] Slides and image cards have correct text with nothing cut off, readable against their colors; mockups use
      test data.
- [ ] Intro and outro match what the video actually shows.
- [ ] Pacing: no step lingers too long on one screen and there are no abrupt cuts.

### Fix loop
1. Screen or target problem: fix the step, `record --scenes N` (from the first affected scene of that profile),
   read the review sheets, `render`, `validate`.
2. Narration or subtitle problem only: fix `narration`, `render`, `validate` (no re-recording).
3. Slide or image problem: fix the image or the scene, `render`, `validate`.

Repeat until there are no errors, and report what was validated in the final summary.
