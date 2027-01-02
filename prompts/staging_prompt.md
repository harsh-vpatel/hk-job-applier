# Autonomous Native Auto-Submit Prompt (JobsDB HK Primary)

Use **Gemini 4 Neon** or **Orchestrator (Neon)** inside `hk-job-applier/` after staging Tier 1 (`7–10`) and Tier 2 (`5–6` Fast-Track) native `"Quick Apply"` roles:

> Use the `stage-hk-applications` skill to list all `staged` native `jobsdb_hk` roles (`scripts/tracker.py list --status staged --limit 50 --json`) and read my local `master_profile.md` (exact CV filename, `resume_version`, screening dropdown defaults, and 3 static Fast-Track cover-letter templates).
>
> Stage my CV from `resumes/` into `browser_sandbox/uploads/` once, then launch a **single batched** `browser` subagent (`Model: "flash"`) to submit up to 10–15 staged native `"Quick Apply"` roles strictly inside `https://hk.jobsdb.com` (`2–5s` step delays, `8–15s` between applications).
>
> For every application:
> - Verify the exact CV filename from `master_profile.md` is selected.
> - **Tier 1 (`7–10`):** Clear JobsDB's cached cover letter completely, paste the tailored plain-text letter verbatim, and verify via `inputValue()`.
> - **Tier 2 (`5–6` Fast-Track):** Select `"Don't include a cover letter"` whenever optional; only if required, clear cached text and paste the matching static template (`AI/ML`, `Data`, or `Software/IT`) from `master_profile.md` verbatim.
> - Audit every pre-selected screening dropdown and language checkbox against `master_profile.md` (downgrade inflated defaults; never check unheld languages).
> - Safety gate: abort without clicking Submit on any unanswerable required custom question and mark it `failed` with `--reason "needs_review: <question>"`.
> - Verify `/apply/success` and `BROWSER_HOST_FACTS`, then run `scripts/tracker.py mark <job_id> --status applied --actor agent` (no `--resume-version` flag on `mark`).
>
> *(Optional Manual Review Mode: add "stop on the final review page before Submit" if you want to inspect and submit manually via `scripts/dashboard.py`.)*
>
> Stop immediately and cancel any active schedule on `HTTP 429`, Cloudflare Turnstile, CAPTCHA, 2FA, login wall, or detached Hub window error. Finish with `scripts/tracker.py stats` and a concise summary by tier.
