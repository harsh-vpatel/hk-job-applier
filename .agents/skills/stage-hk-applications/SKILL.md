---
name: stage-hk-applications
description: >-
  Use this skill to autonomously submit staged native JobsDB HK "Quick Apply" applications
  (Tier 1: 7-10 tailored cover letter; Tier 2: 5-6 credit-saving Fast-Track Apply) via a
  single batched flash /browser subagent with full CV, cover-letter, dropdown, and language
  audits plus the needs_review safety gate, and to record verified outcomes in jobs.db.
  Supports an optional manual-review mode via dashboard.py when explicitly requested.
---

# Auto-Submit Native HK Applications (JobsDB HK Primary)

Follow `RULES.md` §4–§5 strictly: submit only native **`"Quick Apply"`** flows inside `https://hk.jobsdb.com`, never bypass anti-bot checks, audit every pre-selected form field against local `master_profile.md`, and record only host-verified outcomes in `jobs.db`.

## Optional Manual Review Mode

If the user explicitly asks to review before submitting, run `scripts/dashboard.py --port 8765` (`http://127.0.0.1:8765`), pre-fill forms up to the final review page, **stop before clicking Submit**, and wait for user confirmation before running `tracker.py mark <job_id> --status applied --actor user`.

## Autonomous Native Auto-Submit Workflow

1. **Prepare the staged batch & stage the CV once**:
   - Inspect staged native roles (`fit_score >= 5`, `apply_type == "portal_easy_apply"`, `portal == "jobsdb_hk"`):
     ```powershell
     python scripts/tracker.py list --status staged --limit 50 --json
     ```
   - Read local `master_profile.md` (exact CV filename, `resume_version`, visa/notice/salary/language answers, **Standard JobsDB Screening Dropdown Defaults**, and **3 Static Fast-Track Cover Letter Templates**).
   - Separate the batch (max **10–15** native applications per run) into:
     - **Tier 1 (`7–10` — Full Tailored Apply):** read each role's tailored plain-text cover letter from `applications/` (or `scratch/cl_<ext_id>.txt`).
     - **Tier 2 (`5–6` — Fast-Track Apply):** omit optional cover letter, or note the matching static template (`AI/ML`, `Data`, or `Software/IT`) from `master_profile.md` if required by the form.
   - Copy the local CV file from `resumes/<cv_filename>` into `<Artifact Directory>/browser_sandbox/uploads/<cv_filename>` **once** before launching the browser subagent (pass only the bare `<cv_filename>` for upload).

2. **Launch a single batched `browser` subagent (`Model: "flash"`)**:
   - Batch all staged native roles for this run (up to `10–15`) into **one** `browser` subagent invocation to minimize credit consumption.
   - **Strict Domain Lock:** Stay inside `https://hk.jobsdb.com`. If clicking Apply redirects off-domain, abort that listing immediately and report `SKIPPED_EXTERNAL`.
   - **Pacing:** `2–5 seconds` between form steps, `8–15 seconds` between applications.
   - **Anti-bot / login hard stop:** If `HTTP 429`, Cloudflare Turnstile, CAPTCHA, 2FA, login wall, or a detached browser Hub window error appears, stop immediately, cancel any active cron schedule, and report the exact blocker without retrying.

3. **Mandatory JobsDB `"Quick Apply"` Form-Audit Checklist (every listing)**:
   1. **CV check:** Explicitly verify the exact CV filename from `master_profile.md` is selected (never accept an older/default CV). Upload the bare filename from `uploads/` if missing.
   2. **Cover letter check by tier (critical — JobsDB caches prior letters!):**
      - **Tier 1 (`7–10`):** Select `"Write a cover letter"`, **clear the textarea completely**, paste the exact tailored plain-text letter verbatim, verify character-for-character match via `inputValue()`, and confirm on the Review page.
      - **Tier 2 (`5–6` Fast-Track):** Select **`"Don't include a cover letter"`** whenever optional (saves credits and eliminates stale-letter risk). Only if a cover letter is mandatory, clear cached text completely, paste the matching static template (`AI/ML`, `Data`, or `Software/IT`) from `master_profile.md` verbatim, and verify via `inputValue()`.
   3. **Screening dropdown audit:** Inspect **every** pre-selected employer screening answer and downgrade any inflated default to the verified values in `master_profile.md` (e.g., `Less than 1 year` for verified skills, `No experience` / `0 years` for unverified tools/frameworks, accurate visa/notice/salary band).
   4. **Language checkbox audit:** Check **only** verified fluent languages from `master_profile.md` (never check unverified Chinese languages or elementary languages on fluent checklists).
   5. **Safety gate:** If any **required** custom screening question cannot be answered truthfully from `master_profile.md` (e.g., unverified license, personal detail absent from profile, nuanced essay prompt), **do NOT click Submit** — abort that listing and report `NEEDS_REVIEW` with the exact question text and options.
   6. **Confirmation:** After clicking **Submit application**, wait for the `/apply/success` confirmation screen and capture its URL and confirmation text.

4. **Verify host facts & record outcomes in `jobs.db`**:
   - Verify `BROWSER_HOST_FACTS` confirms `visited_origins: https://hk.jobsdb.com` and `blocked_origins: none`.
   - Update each processed job strictly through `scripts/tracker.py` (valid statuses: `new`, `staged`, `applied`, `skipped`, `failed`; never pass `--resume-version` on `mark`):
     - Submitted & `/apply/success` verified:
       ```powershell
       python scripts/tracker.py mark <job_id> --status applied --actor agent
       ```
     - Safety-gated required question:
       ```powershell
       python scripts/tracker.py mark <job_id> --status failed --reason "needs_review: <exact question>" --actor agent
       ```
     - Unexpected external ATS redirect:
       ```powershell
       python scripts/tracker.py mark <job_id> --status skipped --reason "skipped_external: <reason>" --actor agent
       ```

5. **Verify audit trail & summarize**:
   - Run `scripts/tracker.py stats` (and `scripts/tracker.py show <job_id>` if inspecting an individual event trail).
   - Report counts by tier (Tier 1 applied, Tier 2 Fast-Track applied, `needs_review` failures, unexpected external skips), selected CV filenames, audited screening answers, and confirmation URLs.
