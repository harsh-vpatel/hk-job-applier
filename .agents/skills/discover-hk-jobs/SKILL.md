---
name: discover-hk-jobs
description: >-
  Use this skill when searching JobsDB HK and Indeed HK (or importing saved job exports/alerts),
  deduplicating listings into jobs.db, scoring fit 1-10 against master_profile.md, and staging
  high-scoring roles (7+) with tailored cover letters and screening answers in applications/.
---

# Discover, Score & Stage HK Job Listings

Follow `RULES.md` strictly: never fabricate skills or metrics, respect Hong Kong market context, and keep batches small (5–10 listings per session).

## Model Guidance

- Run with **Gemini 4 Neon** (Medium or High thinking for scoring & tailoring; Low thinking for simple title filtering) or **Orchestrator (Neon)** so Neon plans/writes tailored content and Hydrogen runs `tracker.py` commands.

## Workflow Steps

1. **Read candidate ground truth**:
   - Read `master_profile.md` completely. Note `resume_version`, target titles, HKD monthly salary expectations, HK work authorization, notice period, languages, and verified experience.

2. **Collect or import listings (5–10 per batch)**:
   - **Browser discovery (`/browser`):** Search `hk.jobsdb.com` and `hk.indeed.com` for target roles posted in the last 7 days.
     - Stop immediately if a CAPTCHA, Cloudflare check, or unexpected login wall appears—ask the user to solve/sign in first.
     - Extract for each role: `portal` (`jobsdb_hk` or `indeed_hk`), `job_url`, `title`, `company`, `location`, `salary`, `job_description`, `apply_type` (`portal_easy_apply` vs `external_ats`), and `external_ats_url` (if off-site).
   - **Or import saved exports / email alerts** (zero scraping):
     ```bash
     python3 scripts/tracker.py import-json <file.json>
     python3 scripts/tracker.py import-csv <file.csv>
     python3 scripts/tracker.py import-urls <urls.txt>
     python3 scripts/tracker.py import-email <alert.eml>
     ```

3. **Deduplicate & insert into `jobs.db`**:
   - For each extracted browser listing, run:
     ```bash
     python3 scripts/tracker.py upsert \
       --portal jobsdb_hk \
       --url "<job_url>" \
       --title "<title>" \
       --company "<company>" \
       --location "<location>" \
       --salary "<salary>" \
       --apply-type unknown \
       --description "<job_description>"
     ```
   - `tracker.py` canonicalizes URLs, checks `(portal, external_job_id)` and company+title repost fingerprints, and skips duplicates automatically.

4. **Score new listings (1–10) & tailor applications**:
   - Inspect un-scored listings:
     ```bash
     python3 scripts/tracker.py list --status new --json
     ```
   - For each `new` job, evaluate fit from **1 to 10** against `master_profile.md`:
     - **Core skills & domain alignment (5 pts)**
     - **Seniority & verified experience match (2.5 pts)**
     - **HK salary, location/hybrid, language & work-auth fit (2.5 pts)**
   - **If score >= 7** (or user requested staging), draft:
     - `fit_rationale`: concise justification citing verified strengths and honest gaps
     - `matched_skills` & `missing_skills` (strictly truthful)
     - `tailored_summary`: 3–4 sentences tailored to the listing
     - `cover_letter`: concise HK business English (or Traditional Chinese if the posting is in Chinese)
     - `screening_answers`: JSON map for expected HKD monthly salary, notice period, HK work eligibility, and role-specific questions
   - Persist via `scripts/tracker.py stage` (use `--answers-json` or `--answers-file` and `--cover-letter-file` to avoid shell-quoting issues):
     ```bash
     python3 scripts/tracker.py stage <job_id> \
       --score 8 \
       --rationale "<fit_rationale>" \
       --matched-skills "Python,FastAPI,PostgreSQL" \
       --missing-skills "Go" \
       --summary "<tailored_summary>" \
       --cover-letter-file /tmp/cover_letter_<job_id>.txt \
       --answers-file /tmp/answers_<job_id>.json \
       --resume-version "<resume_version>" \
       --status staged
     ```
   - **If score < 7**, record the score and mark `skipped` so it is never re-evaluated:
     ```bash
     python3 scripts/tracker.py stage <job_id> --score 5 --rationale "<why skipped>" --status skipped
     ```

5. **Summarize for user review**:
   - Run `python3 scripts/tracker.py stats` and `python3 scripts/tracker.py list --status staged`.
   - Report new vs duplicate counts, staged roles with scores, any `external_ats` redirects, and honest `missing_skills` gaps.
