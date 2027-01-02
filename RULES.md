# Job Application Pipeline Governance Rules (`RULES.md`)

These rules strictly govern all automated and agent-assisted work inside this Hong Kong job-search workfolder.

## 1. Strict Truthfulness & Hard vs. Soft Screening Criteria

- **Single source of truth:** Only reference employers, job titles, employment dates, degrees, certifications, technical skills, projects, and metrics explicitly listed in the local `master_profile.md`.
- **Never invent or inflate:** Do not fabricate skills, years of experience, leadership scope, revenue/performance numbers, or language fluency to match a job description or pass screening questions.
- **Honest gap analysis:** When a listing requires skills or qualifications missing from `master_profile.md`, log them clearly in `missing_skills` and `fit_rationale` inside `jobs.db` (and the application packet when created).
- **Hard Auto-Skips (always skip regardless of score):**
  1. **Mandatory language not held** (e.g., mandatory Cantonese, Mandarin, or Written Traditional Chinese fluency not verified in `master_profile.md`).
  2. **Hard senior seniority** (`4–5+` years mandatory experience, Lead, Manager, Principal, Director, or mandatory unheld license).
  3. **Blacklisted companies** listed under `## Company Blacklist` in `master_profile.md` (skip without opening).
  4. **External ATS redirects** (`Apply on company site` or any cross-domain redirect off the job board).
- **Soft Stretch Factors (allowed in Tier 2 Fast-Track `5–6`):**
  - `1–3` years experience stretch, partial tech-stack gaps with overlapping fundamentals, contract roles, unverified hirer warning banners, or lower pay bands. Log these transparently in `missing_skills` and `fit_rationale` rather than hard-blocking eligible roles.
- **Traceability:** Record the exact `resume_version` from `master_profile.md` via `scripts/tracker.py stage` on every staged/submitted application so recruiter follow-ups match what was sent.

## 2. Hong Kong Market Context

- **Currency & compensation:** Interpret salaries in **HKD per month** unless explicitly stated as annual, daily, or hourly. Account for Hong Kong norms such as 13th-month double pay, discretionary bonuses, and MPF when evaluating listings and answering expected salary fields from `master_profile.md`.
- **Language expectations:** Respect the listing's requested languages (**English**, **Traditional Chinese / 繁體中文**, **Cantonese / 廣東話**, **Mandarin / 普通話**). Match the candidate's verified proficiency in `master_profile.md` and generate cover letters or short screening answers in the language used by the job posting unless instructed otherwise.
- **Work authorization & notice period:** State HK right-to-work / visa status (e.g., HK Permanent Resident, IANG, Employment Visa sponsorship needed) and notice period accurately from `master_profile.md`.
- **Local terminology & tone:** Write concise, direct Hong Kong business English (or natural Hong Kong Traditional Chinese when applicable)—avoid generic buzzwords or exaggerated fluff.

## 3. Privacy & Sensitive Data Hygiene

- **Public vs. local profile split:**
  - `master_profile.example.md` is the tracked, generic, PII-free template in git.
  - `master_profile.md` is local-only and gitignored—never commit or force-add it to git.
- **Keep sensitive PII out of prompts & `jobs.db`:** Do NOT store HKID numbers, passport numbers, date of birth, phone numbers, email addresses, or full residential street addresses in `master_profile.md`, `jobs.db`, prompts, or `applications/*.md`.
- **Local CV storage:** Store PDF/DOCX resumes exclusively inside `resumes/` (which is gitignored).
- **Workfolder isolation:** Operate strictly within this `hk-job-applier/` workfolder. Never scan unrelated personal or work directories.

## 4. Portal Priority, Two-Tier Scoring & Autonomous Native Auto-Submit

- **Portal priority (Strict Domain Lock):**
  - **Primary (Active):** **JobsDB HK** — `"Quick Apply"` flows hosted entirely within `hk.jobsdb.com`.
  - **Paused / Opt-In Only:** **Indeed HK** (`hk.indeed.com` / `smartapply.indeed.com` `"Easily apply"`) is paused by default due to persistent Cloudflare `HTTP 403` blocks. Do NOT visit Indeed unless explicitly requested by the user.
- **Auto-skip external redirects:** Immediately skip any listing labeled `"Apply on company site"` or any flow that triggers a cross-domain redirect to an external ATS (Workday, Greenhouse, Lever, SmartRecruiters, BambooHR, iCIMS, Taleo, SuccessFactors, Ashby, or employer career portals) without opening external domains.
- **Two-Tier Application Strategy (Flexibility + Credit Efficiency):**
  - **Tier 1 (`7–10` — Full Tailored Apply):** Draft a concise, job-specific plain-text cover letter (no markdown backticks, no PII), stage with `--cover-letter-file`, and auto-submit.
  - **Tier 2 (`5–6` — Fast-Track Apply, Credit-Saving):** Skip per-job LLM cover-letter generation. Stage without `--cover-letter-file`. On JobsDB `"Quick Apply"`, select **`"Don't include a cover letter"`** whenever optional; only if a cover letter is required, paste the matching static plain-text role-family template (`AI/ML`, `Data`, or `Software/IT`) from `master_profile.md` verbatim.
  - **Skip (`1–4` or Hard Auto-Skip):** Record score and rationale in `jobs.db` with status `skipped` so it is never re-evaluated.
- **Autonomous end-to-end submission:** During `/browser` batch execution (unless the user explicitly requests manual review mode), select the exact CV from `resumes/`, audit every pre-selected field/dropdown against `master_profile.md`, handle the cover letter per tier, complete on-platform screening questions, and **click the final "Submit application" button automatically**.
- **Screening question safety gate:** Answer employer screening questions strictly using facts and dropdown defaults in `master_profile.md`. If a required custom question cannot be answered truthfully from `master_profile.md` (e.g., asks for an unverified credential, personal detail not in profile, or nuanced essay prompt), abort submission for that specific listing, log it as `failed` with `--reason "needs_review: <question>"`, and continue to the next listing in the batch.
- **Valid `jobs.db` status conventions (matches `scripts/tracker.py`):**
  - Allowed statuses are strictly: `new`, `staged`, `applied`, `skipped`, `failed`.
  - External redirects -> `tracker.py mark <id> --status skipped --reason "skipped_external: ..." --actor neon`.
  - Blacklisted companies -> skip without opening, or `tracker.py mark <id> --status skipped --reason "blacklisted: ..." --actor neon`.
  - Safety-gated required questions -> `tracker.py mark <id> --status failed --reason "needs_review: ..." --actor agent`.
  - Confirmed submissions (`/apply/success` + host-verified origin) -> `tracker.py mark <id> --status applied --actor agent` (`resume_version` is recorded on `stage`, not `mark`). Never re-apply to or overwrite an already-`applied` record unless explicitly instructed with `--force`.

## 5. Anti-Bot, Credit Efficiency & Batching Guardrails

- **Page 1 ONLY on searches:** Never click Next or load `page=2+` on `hk.jobsdb.com` (reduces `HTTP 429` risk). Prefer hybrid rotations combining recency (`daterange=3&sortmode=ListedDate`) and relevance (`daterange=14`).
- **Pre-filter & pre-dedup before browsing:** Extract all tracked `external_job_id` values via `tracker.py list --portal jobsdb_hk --limit 1000 --json` (plus known repost IDs and blacklisted companies) before launching `/browser`. Pre-filter search cards by title/company before opening detail pages.
- **Controlled batch pacing & credit savings:**
  - Discovery cap: max **12** untracked relevant cards inspected per batch (`3–5s` between page loads).
  - Submission cap: **10–15** native listings per batch, submitted inside a **single** batched `flash` browser subagent run (`2–5s` between form steps, `8–15s` between applications).
- **Never bypass bot checks:** If `HTTP 429`, a CAPTCHA, Cloudflare Turnstile challenge, 2FA prompt, expired login wall, or detached browser Hub window error appears, **pause the batch immediately, cancel any active cron schedule**, and notify the user before resuming.
- **Browser actuation alignment:** Keep `hk.jobsdb.com` permitted in Antigravity's Browser Actuation Rules (and `hk.indeed.com` / `smartapply.indeed.com` paused unless opting back in), while keeping all external domains restricted so no rogue navigation leaves the authenticated job board domains.
