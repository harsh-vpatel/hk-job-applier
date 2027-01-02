---
name: discover-hk-jobs
description: >-
  Use this skill when searching JobsDB HK (primary; Indeed HK paused/opt-in) or importing
  saved job exports/alerts, pre-deduplicating against jobs.db, scoring fit 1-10 against
  local master_profile.md, and performing Two-Tier staging (7-10 tailored cover letter,
  5-6 credit-saving Fast-Track Apply, 1-4 or hard blockers skipped).
---

# Discover, Score & Two-Tier Stage HK Job Listings

Follow `RULES.md` strictly: never fabricate skills or metrics, enforce only the defined hard auto-skips, keep searches strictly on **Page 1**, and conserve credits with Two-Tier staging.

## Portal Priority & Model Guidance

- **Primary portal:** `https://hk.jobsdb.com` (`"Quick Apply"` native only).
- **Paused / opt-in only:** `hk.indeed.com` / `smartapply.indeed.com` (paused due to persistent Cloudflare `HTTP 403` blocks; do NOT visit unless explicitly requested by the user).
- **Models:** Use **Gemini 4 Neon** (Medium/High thinking) or **Orchestrator (Neon)** for scoring and Tier 1 tailoring. Use **`Model: "flash"`** for the `/browser` discovery subagent.

## Workflow Steps

1. **Read local ground truth & build skip lists (before launching `/browser`)**:
   - Read local `master_profile.md` (gitignored). Note `resume_version`, CV filename, target titles, HKD monthly salary expectations, HK work authorization, notice period, languages, **Company Blacklist**, and **Static Fast-Track Cover Letter Templates**.
   - Pre-extract all tracked `external_job_id` values so the browser subagent never re-opens tracked cards:
     ```powershell
     python scripts/tracker.py list --portal jobsdb_hk --limit 1000 --json
     ```
   - Combine tracked IDs with any known repost/duplicate IDs from the session and every company under `## Company Blacklist`.

2. **Hybrid Page-1-Only Browser Discovery (`hk.jobsdb.com`)**:
   - Launch **one** `browser` subagent (`Model: "flash"`) with strict domain lock `https://hk.jobsdb.com` (never follow external redirects, never click any Apply button).
   - **Page 1 ONLY:** Never click Next or load `page=2+` (reduces `HTTP 429` risk).
   - Rotate **2 recency queries** (`daterange=3&sortmode=ListedDate`) + **2 entry-level/target relevance queries** (`daterange=14`, omitting `sortmode`).
   - **Pre-filter search cards before opening detail pages:** skip tracked/repost IDs, blacklisted companies, obvious non-IT roles, and clear `4–5+` yr / Lead / Manager / Director / Principal titles.
   - Inspect details of **at most 12** untracked relevant cards per batch with **3–5 second** pauses between page loads.
   - Extract per card: `portal`, `external_job_id`, `title`, `company`, `location`, `salary_text`, `work_type`, `posted_text`, `url`, `apply_type` (`"portal_easy_apply"` for `"Quick Apply"` vs `"external_ats"` for `"Apply on company site"`), and `job_description` (exact years required, fresh-grad eligibility, required stack, explicit language requirements, unverified hirer warning).
   - **Anti-bot hard stop:** Immediately stop and cancel any active schedule if `HTTP 429`, Cloudflare Turnstile, CAPTCHA, 2FA, login wall, or a detached browser Hub window error appears.
   - **Verify `BROWSER_HOST_FACTS`:** Confirm `visited_origins` is strictly `https://hk.jobsdb.com` and `blocked_origins` is `none`.
   - *Offline alternative (zero scraping):* `scripts/tracker.py import-json <file>`, `import-csv <file>`, `import-urls <file>`, or `import-email <alert.eml>`.

3. **Batch import into `jobs.db`**:
   - Write a UTF-8 JSON array using exact keys **`"apply_type"`** (`"portal_easy_apply"` or `"external_ats"`) and **`"job_description"`** (NOT `"apply_method"` or `"description_summary"`).
   - Import in one call and inspect `new` records:
     ```powershell
     python scripts/tracker.py import-json <batch_jobs.json>
     python scripts/tracker.py list --status new --limit 50 --json
     ```

4. **Two-Tier scoring (1–10) & credit-saving staging**:
   - First apply **Hard Auto-Skips** (skip regardless of score):
     1. **External ATS redirect** (`apply_type == "external_ats"`):
        ```powershell
        python scripts/tracker.py mark <job_id> --status skipped --reason "skipped_external: <summary>" --actor neon
        ```
        *(Never pass `--score 0` to `stage` and never pass `--status skipped_external`.)*
     2. **Blacklisted company** (listed in `master_profile.md`):
        ```powershell
        python scripts/tracker.py mark <job_id> --status skipped --reason "blacklisted: <company>" --actor neon
        ```
     3. **Mandatory language not held** (e.g., Cantonese / Mandarin / Written Chinese fluency absent from `master_profile.md`) or **hard senior seniority** (`4–5+` yrs mandatory, Lead/Manager/Principal, unheld required license): score honestly (`1–4`) and stage as `skipped`.
   - Score remaining native `"Quick Apply"` listings **1–10** against `master_profile.md`:
     - **Core skills & domain alignment (5 pts)**
     - **Seniority & verified experience match (2.5 pts)** *(treat `1–3` yr stretch as a soft factor, not an automatic block)*
     - **HK salary, location/hybrid, language & work-auth fit (2.5 pts)**
   - **Tier 1 (`7–10` — Full Tailored Apply):** Draft a concise, strictly truthful plain-text cover letter (no markdown backticks, no sensitive PII) in `scratch/cl_<ext_id>.txt` and stage (do NOT write a duplicate manual `applications/*.md` file):
     ```powershell
     python scripts/tracker.py stage <job_id> \
       --score 8 \
       --rationale "<concise fit rationale + honest gaps>" \
       --matched-skills "<verified matched skills>" \
       --missing-skills "<honest missing skills>" \
       --cover-letter-file scratch/cl_<ext_id>.txt \
       --resume-version "<resume_version>" \
       --status staged \
       --actor neon
     ```
   - **Tier 2 (`5–6` — Fast-Track Apply, Credit-Saving):** Do **NOT** draft a per-job LLM cover letter. Stage without `--cover-letter-file` (note the matching static template family `AI/ML`, `Data`, or `Software/IT` in `--rationale` in case the JobsDB form requires a cover letter):
     ```powershell
     python scripts/tracker.py stage <job_id> \
       --score 5 \
       --rationale "Fast-Track (Tier 2, template: AI/ML): <concise rationale + stretch factors>" \
       --matched-skills "<verified matched skills>" \
       --missing-skills "<honest missing skills>" \
       --resume-version "<resume_version>" \
       --status staged \
       --actor neon
     ```
   - **Skip (`1–4`):** Record score and mark `skipped` so it is never re-evaluated:
     ```powershell
     python scripts/tracker.py stage <job_id> \
       --score 3 \
       --rationale "<why skipped>" \
       --matched-skills "<matched>" \
       --missing-skills "<missing>" \
       --status skipped \
       --actor neon
     ```

5. **Summarize results**:
   - Run `scripts/tracker.py stats` and `scripts/tracker.py list --status staged`.
   - Report inserted vs duplicate counts, Tier 1 (`7–10`) vs Tier 2 (`5–6` Fast-Track) staged roles, notable optional external leads, blacklisted sightings, and honest `missing_skills` gaps.
