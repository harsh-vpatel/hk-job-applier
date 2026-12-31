# Job Application Pipeline Governance Rules (`RULES.md`)

These rules strictly govern all automated and agent-assisted work inside this Hong Kong job-search workfolder for **JobsDB (HK)** and **Indeed (HK)**.

## 1. Strict Truthfulness (Zero Fabrication)

- **Single source of truth:** Only reference employers, job titles, employment dates, degrees, certifications, technical skills, projects, and metrics explicitly listed in `master_profile.md`.
- **Never invent or inflate:** Do not fabricate skills, years of experience, leadership scope, revenue/performance numbers, or language fluency to match a job description or pass screening questions.
- **Honest gap analysis:** When a listing requires skills or qualifications missing from `master_profile.md`, log them clearly in `missing_skills` inside the application packet and `jobs.db`. Skip listings where a missing qualification is an explicit hard blocker (e.g., mandatory years of experience or required license not held).
- **Traceability:** Record the exact `resume_version` from `master_profile.md` on every submitted application in `jobs.db` so recruiter follow-ups match what was sent.

## 2. Hong Kong Market Context

- **Currency & compensation:** Interpret salaries in **HKD per month** unless explicitly stated as annual, daily, or hourly. Account for Hong Kong norms such as 13th-month double pay, discretionary bonuses, and MPF when evaluating listings and answering expected salary fields from `master_profile.md`.
- **Language expectations:** Respect the listing's requested languages (**English**, **Traditional Chinese / 繁體中文**, **Cantonese / 廣東話**, **Mandarin / 普通話**). Match the candidate's verified proficiency in `master_profile.md` and generate cover letters or short screening answers in the language used by the job posting unless instructed otherwise.
- **Work authorization & notice period:** State HK right-to-work / visa status (e.g., HK Permanent Resident, IANG, Employment Visa sponsorship needed) and notice period accurately from `master_profile.md`.
- **Local terminology & tone:** Write concise, direct Hong Kong business English (or natural Hong Kong Traditional Chinese when applicable)—avoid generic buzzwords or exaggerated fluff.

## 3. Privacy & Sensitive Data Hygiene

- **Keep sensitive PII out of prompts & `jobs.db`:** Do NOT store HKID numbers, passport numbers, date of birth, or full residential street addresses in `master_profile.md`, `jobs.db`, prompts, or `applications/*.md`.
- **Local CV storage:** Store PDF/DOCX resumes exclusively inside `resumes/` (which is gitignored).
- **Workfolder isolation:** Operate strictly within this `hk-job-applier/` workfolder. Never scan unrelated personal or work directories.

## 4. Autonomous Native-Apply & Auto-Submit Policy

- **Native-only scope (Strict Domain Lock):** Only process listings supporting native on-platform submission:
  - **JobsDB HK:** `"Quick Apply"` flows hosted entirely within `hk.jobsdb.com`.
  - **Indeed HK:** `"Easily apply"` flows hosted entirely within `hk.indeed.com` / `smartapply.indeed.com`.
- **Auto-skip external redirects:** Immediately skip any listing labeled `"Apply on company site"` or any flow that triggers a cross-domain redirect to an external ATS (Workday, Greenhouse, Lever, SmartRecruiters, BambooHR, iCIMS, Taleo, SuccessFactors, Ashby, or employer career portals). Log these in `jobs.db` with status `skipped_external` without opening new external tabs/domains.
- **Autonomous end-to-end submission:** During `/browser` batch execution, select the matching tailored CV from `resumes/`, populate contact/availability/compensation fields from `master_profile.md`, complete on-platform screening questions, and **click the final "Submit Application" button automatically**.
- **Screening question safety gate:** Answer employer screening questions strictly using facts in `master_profile.md`. If a required custom question cannot be answered truthfully from `master_profile.md` (e.g., asks for an unverified credential, personal detail not in profile, or nuanced essay prompt), abort submission for that specific listing, mark it `needs_review` in `jobs.db`, and continue to the next listing in the batch.
- **Post-submit logging & deduplication:** Immediately upon confirming the platform's submission confirmation screen, log the application packet in `applications/` and update `jobs.db` status to `applied` with timestamp and `resume_version`. Never re-apply to or overwrite an already-`applied` job record unless explicitly instructed with `--force`.

## 5. Anti-Bot & Batching Guardrails

- **Controlled batch pacing:** Process **10–15 native listings per batch run** with randomized human-like delays between actions (2–5 seconds between form steps, 8–15 seconds between applications) to avoid rate limits or bot detection on `hk.jobsdb.com` and `hk.indeed.com`.
- **Never bypass bot checks:** If a CAPTCHA, Cloudflare challenge, 2FA prompt, or expired login wall appears, pause the batch immediately and notify the user to re-authenticate in their desktop browser session before resuming.
- **Browser actuation alignment:** Keep `hk.jobsdb.com`, `hk.indeed.com`, and `smartapply.indeed.com` permitted in Antigravity's Browser Actuation Rules, while keeping all external domains restricted so no rogue navigation leaves the authenticated job board domains.