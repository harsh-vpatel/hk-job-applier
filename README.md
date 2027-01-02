# HK Job Agent (`JobsDB HK` Primary with Gemini 4 Neon + SQLite)

A lightweight, **zero-dependency** job application pipeline for **JobsDB (HK)** (with **Indeed HK** paused / opt-in only due to Cloudflare `HTTP 403` blocks). **Gemini 4 Neon** in Google Antigravity handles Two-Tier fit scoring, Hong Kong market tailoring, and `/browser` orchestration while a local SQLite database (`jobs.db`) and standard-library Python scripts handle deterministic deduplication, staging packets, and optional review.

> **Zero external dependencies:** Runs purely on Python 3.12's standard library—no cloud database, no Docker, and no `pip install` required.

## Workspace Layout

```text
hk-job-applier/
├── RULES.md                    # Strict truthfulness, hard/soft criteria, Two-Tier auto-submit & anti-bot guardrails
├── AGENTS.md                   # Auto-discovered Antigravity workspace instructions
├── master_profile.example.md   # Tracked, generic, PII-free public profile template
├── master_profile.md           # Local-only (gitignored) profile, blacklist, dropdown defaults & static templates
├── jobs.db                     # Local SQLite database (jobs + application_events audit log, gitignored)
├── applications/               # Generated Markdown application packets (gitignored)
├── resumes/                    # Your private PDF/DOCX CVs (gitignored)
├── prompts/                    # Ready-to-paste discovery & auto-submit prompts (/automation ready)
├── .agents/skills/             # discover-hk-jobs & stage-hk-applications workspace skills
├── scripts/
│   ├── tracker.py              # Deduplicating SQLite tracker, HK normalizer & importers
│   └── dashboard.py            # Optional local web review UI (http://127.0.0.1:8765)
├── examples/                   # Sample HK JSON & .eml alert fixtures for testing
└── tests/                      # Automated unittest suite
```

## 1. Two-Tier Application Strategy (Coverage + Credit Efficiency)

- **Tier 1 (`7–10` — Full Tailored Apply):** Drafts a concise, truthful plain-text tailored cover letter and auto-submits natively on `hk.jobsdb.com`.
- **Tier 2 (`5–6` — Fast-Track Apply):** Skips per-job LLM cover-letter generation to save credits. On JobsDB `"Quick Apply"`, selects `"Don't include a cover letter"` when optional, or pastes one of 3 static plain-text role-family templates (`AI/ML`, `Data`, `Software/IT`) from `master_profile.md` when required.
- **Skip (`1–4` or Hard Auto-Skip):** Always skips external ATS redirects, blacklisted companies, mandatory unheld languages, and hard senior (`4–5+` yrs / Lead / Manager / Principal) listings.

## 2. Selecting & Configuring Gemini 4 Neon in Antigravity

- **Model selector:** Choose **Gemini 4 Neon** (or **Orchestrator (Neon)** so Neon plans/writes while Gemini 4 Hydrogen runs fast `tracker.py` and file steps).
- **Browser subagents:** Use **`Model: "flash"`** and batch multiple native submissions (`10–15` max) into a single browser subagent run per batch to stretch quota/credits.

## 3. Desktop Browser Allowlist & Interactive Sign-In

1. Open **Settings > Browser > Browser Actuation Rules** in Antigravity.
2. Add `hk.jobsdb.com` to **Allow** (keep `hk.indeed.com` / `smartapply.indeed.com` paused unless opting back in).
3. Keep all external career portals (Workday, Greenhouse, Lever, etc.) restricted / on **Ask** so `/browser` never leaves the authenticated job board domain.
4. Sign in to **JobsDB HK** in the built-in browser tab before running `/browser` discovery or auto-submit batches.

## 4. Quick Start

1. **Create your local-only profile (kept out of git):**
   - Copy `master_profile.example.md` to `master_profile.md` (already gitignored).
   - Fill in your verified experience, metrics, `resume_version`, HK work authorization, notice period, HKD monthly salary expectations, company blacklist, JobsDB dropdown defaults, and 3 static Fast-Track cover-letter templates (keep sensitive PII like HKID, passport, DOB, phone, email, and street address out of it).
   - Place your PDF CV inside `resumes/` and update the path in `master_profile.md`.
2. **Initialize `jobs.db`:**
   ```bash
   python3 scripts/tracker.py init
   ```
3. **Discover, deduplicate & Two-Tier stage (Page 1 only, max 12 inspected cards/batch):**
   - Paste `prompts/discovery_prompt.md` into **Gemini 4 Neon** / **Orchestrator (Neon)** (or run via `/schedule`).
   - *Alternative offline ingestion (zero scraping):*
     ```bash
     python3 scripts/tracker.py import-email examples/sample_alert.eml
     python3 scripts/tracker.py import-json examples/sample_jobs.json
     ```
4. **Autonomous native auto-submit (JobsDB HK `"Quick Apply"`):**
   - Paste `prompts/staging_prompt.md` to submit staged Tier 1 and Tier 2 native roles in a single batched `flash` subagent run with full CV, cover-letter, dropdown, and language audits plus the `needs_review` safety gate.
5. **Optional manual review dashboard:**
   ```bash
   python3 scripts/dashboard.py --port 8765
   ```
   Open `http://127.0.0.1:8765` to inspect scores, edit packets in `applications/`, copy cover letters, or mark jobs `applied` / `skipped` / `failed`.

## 5. Running Tests

```bash
python3 -m unittest discover -s tests -v
```
