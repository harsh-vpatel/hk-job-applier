# Discovery & Scoring Prompt (Interactive or Daily `/automation`)

Use **Gemini 4 Neon** (Medium or High thinking) or **Orchestrator (Neon)** inside `hk-job-applier/`:

> Use `/browser` and the `discover-hk-jobs` skill to search `hk.jobsdb.com` and `hk.indeed.com` for my target roles in `master_profile.md` posted in the last 7 days (process at most 5–10 new listings in this run).
>
> Extract each listing's portal, title, company, location, salary, job URL, apply type (`portal_easy_apply` vs `external_ats`), and job description.
>
> Run `python3 scripts/tracker.py upsert` to deduplicate against `jobs.db`. For every new listing, score fit `1–10` strictly against `master_profile.md` and `RULES.md` (never fabricating skills or experience).
>
> For roles scoring `7+`, use `python3 scripts/tracker.py stage` to save the score, rationale, matched/missing skills, tailored cover letter, and Hong Kong screening answers into `jobs.db` and `applications/` with status `staged`. For roles below `7`, record the score and mark `skipped`.
>
> Stop immediately if a CAPTCHA, Cloudflare challenge, or login wall appears. Summarize what was inserted, skipped as duplicate, and staged for my review.
