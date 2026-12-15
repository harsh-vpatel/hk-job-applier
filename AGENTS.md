---
description: Workspace rules for the local Gemini 4 Neon + SQLite HK job application pipeline (JobsDB HK & Indeed HK).
---

# HK Job Agent — Workspace Instructions

@[RULES.md](./RULES.md)

## Workspace Layout & Source of Truth

- **`master_profile.md`**: Approved career history, `resume_version`, HK work authorization, notice period, HKD salary expectations, languages, verified metrics, and standard screening Q&A.
- **`jobs.db`**: Local SQLite tracker (`jobs` and `application_events` tables).
- **`applications/`**: Staged Markdown application packets (`<id>_<company>_<title>.md`) containing cover letters and screening answers.
- **`resumes/`**: Local PDF/DOCX CV files (gitignored; do not read or echo raw binary/PII contents unnecessarily).
- **`scripts/tracker.py`**: Deterministic Python 3.12 stdlib CLI for initializing, deduplicating, importing, staging, and marking jobs in `jobs.db`.
- **`scripts/dashboard.py`**: Zero-dependency local HTTP review dashboard (`http://127.0.0.1:8765`).

## Operating Rules for Gemini 4 Neon / Orchestrator (Neon)

1. **Always use `scripts/tracker.py` for database mutations** rather than writing ad-hoc `sqlite3` SQL so URL canonicalization, multi-layer deduplication, HKD salary normalization, ATS classification, and `application_events` audit logging stay consistent.
2. **Recommended model pairing**: Use **Gemini 4 Neon** (Medium or High thinking) for scoring fit against `master_profile.md`, drafting truthful cover letters/answers, and navigating tricky forms; or use **Orchestrator (Neon)** so Neon plans/writes while Gemini 4 Hydrogen runs fast `tracker.py` / file steps. Use Low thinking for simple title filtering.
3. **Follow the two workspace skills**:
   - `.agents/skills/discover-hk-jobs/SKILL.md` for discovery, deduplication, scoring (1–10), and staging (`7+` -> `staged`).
   - `.agents/skills/stage-hk-applications/SKILL.md` for opening `staged` jobs via `/browser`, pre-filling forms, stopping on the final review/submit page, and recording confirmed outcomes.
