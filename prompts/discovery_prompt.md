# Discovery & Two-Tier Staging Prompt (Interactive or Scheduled `/automation`)

Use **Gemini 4 Neon** (Medium or High thinking) or **Orchestrator (Neon)** inside `hk-job-applier/`:

> Use `/browser` (`Model: "flash"`) and the `discover-hk-jobs` skill to search `hk.jobsdb.com` (**Page 1 ONLY**; leave `hk.indeed.com` paused unless explicitly requested) using a hybrid rotation of 2 recency queries (`daterange=3&sortmode=ListedDate`) and 2 entry-level/target relevance queries (`daterange=14`) matched to my local `master_profile.md`.
>
> Before launching `/browser`, extract all tracked `jobsdb_hk` `external_job_id` values via `scripts/tracker.py list --portal jobsdb_hk --limit 1000 --json` and exclude them along with known repost IDs and blacklisted companies in `master_profile.md`. Pre-filter search cards before opening detail pages, inspect at most 12 untracked relevant cards per batch (`3–5s` pauses), and verify `BROWSER_HOST_FACTS`.
>
> Import discovered roles in one call via `scripts/tracker.py import-json` using exact keys `"apply_type"` (`"portal_easy_apply"` / `"external_ats"`) and `"job_description"`.
>
> Apply only the Hard Auto-Skips defined in `RULES.md` (external ATS redirects, blacklisted companies, mandatory unheld languages, hard senior `4–5+` yrs / Lead / Manager / Principal). Score remaining native `"Quick Apply"` roles `1–10` strictly against `master_profile.md` (zero fabrication):
> - **Tier 1 (`7–10`):** Draft a concise plain-text tailored cover letter and stage with `tracker.py stage --cover-letter-file ... --resume-version <ver> --status staged --actor neon`.
> - **Tier 2 (`5–6` Fast-Track):** Do NOT draft a custom LLM cover letter — stage with `tracker.py stage --resume-version <ver> --status staged --actor neon` (note matching static template family `AI/ML`, `Data`, or `Software/IT`).
> - **Skip (`1–4` or hard blocker):** Stage as `skipped` (or `mark --status skipped --reason "skipped_external: ..."` / `"blacklisted: ..."`).
>
> Stop immediately and cancel any active schedule if `HTTP 429`, Cloudflare Turnstile, CAPTCHA, 2FA, login wall, or a detached Hub window error appears. Summarize inserted vs duplicate counts, Tier 1 vs Tier 2 staged roles, and notable external leads.
