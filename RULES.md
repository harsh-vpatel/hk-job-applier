# Job Application Pipeline Governance Rules (`RULES.md`)

These rules strictly govern all automated and agent-assisted work inside this Hong Kong job-search workfolder for **JobsDB (HK)** and **Indeed (HK)**.

## 1. Strict Truthfulness (Zero Fabrication)

- **Single source of truth:** Only reference employers, job titles, employment dates, degrees, certifications, technical skills, projects, and metrics explicitly listed in `master_profile.md`.
- **Never invent or inflate:** Do not fabricate skills, years of experience, leadership scope, revenue/performance numbers, or language fluency to match a job description.
- **Honest gap analysis:** When a listing requires skills or qualifications missing from `master_profile.md`, list them clearly in `missing_skills` inside the staging packet and `jobs.db` without claiming mastery of the missing item.
- **Traceability:** Record the exact `resume_version` from `master_profile.md` on every staged and submitted application so recruiter follow-ups match what was sent.

## 2. Hong Kong Market Context

- **Currency & compensation:** Interpret salaries in **HKD per month** unless explicitly stated as annual, daily, or hourly. Account for Hong Kong norms such as 13th-month double pay, discretionary bonuses, and MPF when assessing fit.
- **Language expectations:** Respect the listing's requested languages (**English**, **Traditional Chinese / 繁體中文**, **Cantonese / 廣東話**, **Mandarin / 普通話**). Match the candidate's verified proficiency in `master_profile.md` and draft cover letters/answers in the language used by the job posting unless instructed otherwise.
- **Work authorization & notice period:** State HK right-to-work / visa status (e.g., HK Permanent Resident, IANG, Employment Visa sponsorship needed) and notice period accurately from `master_profile.md`.
- **Local terminology & tone:** Write concise, direct Hong Kong business English (or natural Hong Kong Traditional Chinese when applicable)—avoid generic buzzwords or exaggerated fluff.

## 3. Privacy & Sensitive Data Hygiene

- **Keep sensitive PII out of prompts & `jobs.db`:** Do NOT store HKID numbers, passport numbers, date of birth, or full residential street addresses in `master_profile.md`, `jobs.db`, prompts, or `applications/*.md`.
- **Local CV storage:** Store PDF/DOCX resumes exclusively inside `resumes/` (which is gitignored).
- **Workfolder isolation:** Operate strictly within this `hk-job-applier/` workfolder. Never scan unrelated personal or work directories.

## 4. Human-in-the-Loop Submit Gate

- **Never blind-submit:** Never click a final "Submit Application" button on JobsDB HK, Indeed HK, or any employer portal, and never mark a job as `applied` in `jobs.db` without explicit human confirmation.
- **Mandatory final-page pause:** During `/browser` staging, fill fields and upload the CV from `resumes/`, then **STOP on the final review/submit page** so the user can visually verify every field and click Submit themselves.
- **Protect finalized records:** Do not overwrite an already-`applied` job record or packet unless explicitly instructed with `--force`.

## 5. Anti-Bot & Batching Guardrails

- **Small batches only:** Process **5–10 listings per session** to avoid triggering rate limits, Cloudflare checks, or CAPTCHAs on `hk.jobsdb.com` and `hk.indeed.com`.
- **Never bypass bot checks:** If a CAPTCHA, Cloudflare challenge, or login wall appears, halt immediately and ask the user to handle it directly in their desktop browser session.
- **External ATS redirects:** Treat off-site ATS portals (Workday, Greenhouse, Lever, SmartRecruiters, BambooHR, iCIMS, Taleo, SuccessFactors, Ashby, company career sites) as high-friction. Keep external domains on **Ask** in Antigravity's Browser Actuation Rules so `/browser` pauses and lets Gemini 4 Neon adapt to the custom form with human review.
