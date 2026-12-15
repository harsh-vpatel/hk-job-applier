# Human-in-the-Loop Form Staging Prompt

Use **Gemini 4 Neon** (Medium or High thinking) inside `hk-job-applier/` in the **desktop Antigravity App** after reviewing your `staged` roles:

> Use the `stage-hk-applications` skill to list all `staged` jobs in `jobs.db` (`python3 scripts/tracker.py list --status staged`).
>
> For the next staged job (starting with the highest `fit_score`), read its packet in `applications/` and my verified details in `master_profile.md`.
>
> Open `job_url` using `/browser`. Upload my CV from `resumes/`, fill out the application fields and screening questions using the tailored packet, and **STOP on the final review/submit page** so I can verify everything and click Submit myself.
>
> If an external ATS redirect or login/CAPTCHA prompt appears, pause and notify me immediately. Do NOT click final Submit and do NOT run `tracker.py mark --status applied` until I confirm I have submitted the application.
