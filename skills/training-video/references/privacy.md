# Privacy and personal data

Training videos travel far: intranets, shared drives, video platforms, email. Treat any real personal data as
forbidden in the video, the guide, the script and every working file. This matters even more in regulated
settings such as healthcare, finance and education (GDPR, HIPAA, LGPD and similar laws).

## Rules
1. **Test data only.** Use test accounts and test records (list them in `test_data` in the config). Never type,
   show or narrate data about real people.
2. **Blur everything else.** Lists, tables, calendars and records often show other people. Add `blur` rules (CSS
   with `except` for the test record, or a regex for IDs, phone numbers and emails) and confirm them on the review
   sheets **and** on the validation sheets. Blur is applied in the browser before every screenshot, so the raw
   captures are blurred too.
3. **No personal data in narration.** Narration text is sent to Microsoft's speech service. Never put names, ID
   numbers, phone numbers or record numbers in it.
4. **Credentials stay out of files.** Users and passwords live in `~/.training-video/.env` and are referenced as
   `{{env:NAME}}`. The `sessions/` folder holds logged-in cookies: never share or commit it.
5. **Messages and notifications** (SMS, chat, email to a customer or patient): explain them with an `image` scene
   built from an HTML mockup with test data; never record real conversations.
6. **Real actions** (clicks that send, save or delete) only in a test environment, only with `"allow": true`, and
   only when agreed with the user.
7. **Deliverables:** before delivering, confirm on the sheets that no frame exposes real data. If one does, fix it
   and render again; never deliver "almost right".
8. **Working folders** (`capture/`, `review/`, `validation/`, `sessions/`, `recording.json`) may contain screens
   and captured values. Keep them local and delete them once the video is approved if your policy requires it.
