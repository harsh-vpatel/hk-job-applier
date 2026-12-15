# HK Job Agent (`JobsDB HK` & `Indeed HK` with Gemini 4 Neon + SQLite)

A lightweight, **zero-dependency**, human-in-the-loop job application workspace for **JobsDB (HK)** and **Indeed (HK)**. **Gemini 4 Neon** in Google Antigravity handles fit scoring, Hong Kong market tailoring, and `/browser` orchestration while a local SQLite database (`jobs.db`) and standard-library Python scripts handle deterministic deduplication, staging packets, and review.

> **Zero external dependencies:** Runs purely on Python 3.12's standard library—no cloud database, no Docker, and no `pip install` required.

## Workspace Layout

```text
hk-job-applier/
├── RULES.md                    # Strict truthfulness, HK context & human-in-the-loop submit gates
├── AGENTS.md                   # Auto-discovered Antigravity workspace instructions
├── master_profile.md           # Approved CV facts, HKD salary range, visa status & standard Q&A
├── jobs.db                     # Local SQLite database (jobs + application_events audit log)
├── applications/               # Generated Markdown cover letters & screening answer packets
├── resumes/                    # Your private PDF/DOCX CVs (gitignored)
├── prompts/                    # Ready-to-paste discovery & staging prompts (/automation ready)
├── scripts/
│   ├── tracker.py              # Deduplicating SQLite tracker, HK normalizer & importers
│   └── dashboard.py            # Local web review UI (http://127.0.0.1:8765)
├── examples/                   # Sample HK JSON & .eml alert fixtures for testing
└── tests/                      # Automated unittest suite
```

## 1. Selecting & Configuring Gemini 4 Neon in Antigravity

- **Model selector:** Choose **Gemini 4 Neon** under the prompt box (available on paid Google AI Pro, Google AI Ultra, and Gemini Enterprise plans).
  - **Medium / High thinking:** Recommended for scoring job descriptions against `master_profile.md`, drafting tailored cover letters/screening answers, and adapting to multi-step forms.
  - **Low thinking:** Useful for quick batch title filtering.
- **Recommended — `Orchestrator (Neon)`:** Select **Orchestrator** with **Gemini 4 Neon** as the planner and **Gemini 4 Hydrogen** as the executor. Neon handles job evaluation, tailoring, and stuck browser states while Hydrogen runs fast `tracker.py` updates and file edits—stretching your quota.
- **Optional Personal Gemini API Key (`v2.38.0+`, Personal Google Accounts):** In the desktop Antigravity App, you can optionally paste a Gemini Developer API key under **Settings > Models > API Keys** and relaunch so local conversations bill to your API key instead of your plan quota. *(Applies to local conversations in the desktop App only; cloud conversations still use your Antigravity plan.)*

## 2. Desktop Browser Allowlist & Interactive Sign-In

> **Important:** Interactive browser sign-in, 2FA/CAPTCHA handling, and clicking final Submit happen in the **desktop Antigravity App** (or your local desktop browser), not inside headless remote sandboxes.

1. Open **Settings > Browser > Browser Actuation Rules** in Antigravity.
2. Add `hk.jobsdb.com` and `hk.indeed.com` to **Allow** so `/browser` can search results smoothly.
3. Keep external company career portals (Workday, Greenhouse, Lever, etc.) on **Ask** so `/browser` automatically pauses on off-site ATS redirects.
4. Sign in to **JobsDB HK** and **Indeed HK** in the built-in browser tab before running `/browser` discovery or staging (or sign in when the browser pauses).

## 3. Quick Start

1. **Customize your ground truth:**
   - Edit `master_profile.md` with your real experience, verified metrics, `resume_version`, HK work authorization, notice period, and HKD monthly salary expectations.
   - Put your PDF CV inside `resumes/` and update the path in `master_profile.md`.
2. **Initialize `jobs.db`:**
   ```bash
   python3 scripts/tracker.py init
   ```
3. **Discover, deduplicate & score (5–10 jobs per batch):**
   - Paste `prompts/discovery_prompt.md` into **Gemini 4 Neon** / **Orchestrator (Neon)** (or save it as a daily `/automation`).
   - *Alternative offline ingestion (zero scraping):*
     ```bash
     python3 scripts/tracker.py import-email examples/sample_alert.eml
     python3 scripts/tracker.py import-json examples/sample_jobs.json
     ```
4. **Review & edit staged packets locally:**
   ```bash
   python3 scripts/dashboard.py --port 8765
   ```
   Open `http://127.0.0.1:8765` to inspect scores, edit packets in `applications/`, copy cover letters, or mark jobs `applied` / `skipped` / `failed`.
5. **Pre-fill forms & confirm submission:**
   - Paste `prompts/staging_prompt.md` so `/browser` fills fields and **stops on the final review/submit page**.
   - Once you click Submit yourself, confirm to log the timestamp and audit event:
     ```bash
     python3 scripts/tracker.py mark <job_id> --status applied --actor user
     ```

## 4. Running Tests

```bash
python3 -m unittest discover -s tests -v
```
