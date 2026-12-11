# Narration, annotations and structure

## Structure
- Start with `intro` and end with `outro`.
- Right after the intro, a "What you will learn" `slide` (3 to 5 bullets) when the video runs longer than about
  two minutes.
- Most of the video is screen demonstration. Use slides only when they add something (concepts, summary, tips).
- Use an `image` scene for what cannot be recorded: a text message, an email, a printed receipt, a paper form.
  Write the mockup as HTML and render it with `snapshot`, always with test data.
- Split long flows into several `screen` scenes with a short `section` title.
- Length: about 2.6 spoken words per second plus about one second per step. `check` prints the estimate.
- When the user wants something quick and plain: no slides, one sentence per step, `"pace": "fast"`.

## Narration
- Write in the language of the audience and pick a matching voice (`voices --locale`).
- Sound like an experienced instructor talking to a learner: complete sentences, connectives ("now", "next",
  "notice that"), and no repeated sentence pattern back to back.
- Each step: one to three sentences (8 to 35 words). Intro and outro: two to four sentences.
- **Narration describes what the screen shows in that step.** For a click, say what is being done and why; the
  screen changes near the end of the sentence. For typing, say what to type ("type the patient's full name").
- Never read URLs, codes, symbols or placeholders aloud. Say "type the booking code you wrote down", never the
  captured value.
- Never mention recording constraints ("we won't click this", "just pointing"). Explain the function instead ("when
  you click Send, the message goes to every selected patient").
- Explain modals when they appear (a `point` step with `spotlight`), then close them (a `click` step).
- The outro never claims results the video did not show.
- Pronunciation: if the voice mangles an acronym or a term, rewrite it the way it is spoken.

## Annotations
- `circle` for buttons and icons, `box` for fields and areas, `arrow` for small things, `spotlight` to draw attention
  to an area, `underline` for text, `none` for transitions.
- Vary the shapes and do not highlight everything. Add a `label` only when it helps (up to 4 words, naming the
  function: "New patient", "Filter by date"). Never labels like "Do not click".
- `zoom: true` for small elements, numbers and codes.
- Never point at things unrelated to the narration (logo, footer) or at something behind an open modal.

## Continuity and state
- Scenes of the same profile share one session: do not repeat steps just to "go back".
- Elements that only appear after an action (a modal, options, dependent fields) need the step that makes them
  appear first.
- After clicks that load something, use `after` with `wait_text` or `wait_gone` so the "after" capture shows the
  result and not a spinner.
- Lists with search (select2, comboboxes): a single `select` step with the option text.
- Agreement boxes: `check`, never `click`.
