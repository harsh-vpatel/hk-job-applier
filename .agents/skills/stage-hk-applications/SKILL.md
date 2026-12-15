---
name: stage-hk-applications
description: >-
  Use this skill when reviewing staged HK applications, launching the local review
  dashboard, pre-filling JobsDB HK / Indeed HK / ATS application forms with /browser
  up to the final review page, and recording confirmed outcomes in jobs.db.
---

# Stage & Submit Applications (Human-in-the-Loop)

Follow `RULES.md` strictly: **never click the final Submit button** and **never mark a job `applied` without explicit user confirmation**.

## Workflow Steps

1. **Inspect staged applications**:
   ```bash
   python3 scripts/tracker.py list --status staged
   ```
   To let the user browse, edit packets, or copy cover letters in a local web UI:
   ```bash
   python3 scripts/dashboard.py --port 8765
   ```
   (Opens on `http://127.0.0.1:8765`.)

2. **Prepare for `/browser` pre-fill (Desktop Antigravity App)**:
   - Read `master_profile.md` (including `resumes/<cv_file>`) and the job's packet in `applications/`.
   - Check the job's `apply_type` (`portal_easy_apply` vs `external_ats`).
   - Note: Interactive browser login/takeover works in the **desktop Antigravity App** (where `hk.jobsdb.com` and `hk.indeed.com` are on **Allow** and external career sites remain on **Ask** under `Settings > Browser > Browser Actuation Rules`).

3. **Pre-fill up to the final review/submit page**:
   - Open `job_url` via `/browser`.
   - If a login prompt, CAPTCHA, or external ATS **Ask** confirmation appears, pause cleanly and wait for the user.
   - Upload the CV from `resumes/` and populate form fields / cover letter / screening questions using only verified details from `master_profile.md` and the `applications/` packet.
   - **STOP on the final review/submit page** and ask the user to inspect every field and click Submit themselves.

4. **Record the confirmed outcome in `jobs.db`**:
   - After the user confirms submission:
     ```bash
     python3 scripts/tracker.py mark <job_id> --status applied --actor user
     ```
   - If the user decides to pass or hits a broken form:
     ```bash
     python3 scripts/tracker.py mark <job_id> --status skipped --reason "User skipped after review"
     # or:
     python3 scripts/tracker.py mark <job_id> --status failed --reason "External ATS form expired"
     ```

5. **Verify audit trail**:
   ```bash
   python3 scripts/tracker.py show <job_id>
   python3 scripts/tracker.py stats
   ```
