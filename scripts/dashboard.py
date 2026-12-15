#!/usr/bin/env python3
"""Zero-dependency local HTTP review dashboard for HK Job Agent.

Uses Python 3.12 standard library only (http.server + sqlite3 via tracker.py).
Serves on http://127.0.0.1:8765 by default for reviewing scores, editing
Markdown application packets, and logging human-confirmed status transitions.
"""

from __future__ import annotations

import argparse
import html
import json
import sqlite3
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import tracker  # noqa: E402


def _esc(val: Any) -> str:
    if val is None:
        return ""
    return html.escape(str(val), quote=True)


def _safe_http_url(url: str | None) -> str:
    if not url:
        return "#"
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() in {"http", "https"}:
        return html.escape(url.strip(), quote=True)
    return "#"


def _resolve_packet_path(job: dict[str, Any], apps_dir: Path, *, create_if_missing: bool) -> Path | None:
    """Resolve packet path strictly within apps_dir to prevent path traversal."""
    apps_root = apps_dir.resolve()
    apps_root.mkdir(parents=True, exist_ok=True)
    raw_ap = job.get("application_path")

    if raw_ap:
        ap_path = Path(raw_ap)
        if ap_path.is_absolute():
            candidate = ap_path.resolve()
        elif raw_ap.startswith(f"{apps_dir.name}/") or raw_ap.startswith(f"{apps_dir.name}\\"):
            candidate = (apps_root.parent / ap_path).resolve()
        else:
            candidate = (apps_root / ap_path).resolve()

        if not candidate.is_relative_to(apps_root):
            raise PermissionError("Invalid packet path outside applications directory.")
        return candidate

    if not create_if_missing:
        return None

    filename = (
        f"{int(job['id']):04d}_"
        f"{tracker.slugify(job['company'], 24)}_"
        f"{tracker.slugify(job['title'], 32)}.md"
    )
    candidate = (apps_root / filename).resolve()
    if not candidate.is_relative_to(apps_root):
        raise PermissionError("Invalid generated packet path outside applications directory.")
    return candidate


def _default_packet_template(job: dict[str, Any]) -> str:
    return tracker._render_staging_packet(
        job=job,
        fit_score=job.get("fit_score"),
        fit_rationale=job.get("fit_rationale"),
        matched_skills=job.get("matched_skills") or [],
        missing_skills=job.get("missing_skills") or [],
        tailored_summary=None,
        cover_letter=None,
        screening_answers={},
        resume_version=job.get("resume_version"),
    )


BASE_CSS = """
:root {
  --bg: #f6f8fb;
  --card: #ffffff;
  --ink: #0f172a;
  --muted: #475569;
  --border: #e2e8f0;
  --accent: #1d4ed8;
  --accent-soft: #eff6ff;
  --good: #15803d;
  --good-bg: #dcfce7;
  --warn: #b45309;
  --warn-bg: #fef3c7;
  --bad: #b91c1c;
  --bad-bg: #fee2e2;
  --neutral-bg: #f1f5f9;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  background: var(--bg);
  color: var(--ink);
  line-height: 1.5;
}
header {
  background: #0f172a;
  color: #f8fafc;
  padding: 16px 24px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}
header a { color: #f8fafc; text-decoration: none; font-weight: 700; font-size: 1.1rem; }
header .sub { color: #94a3b8; font-size: 0.875rem; }
main { max-width: 1200px; margin: 24px auto; padding: 0 20px 48px; }
.kpis {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
  gap: 12px;
  margin-bottom: 20px;
}
.kpi {
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px 16px;
}
.kpi .label { font-size: 0.78rem; text-transform: uppercase; color: var(--muted); letter-spacing: 0.04em; }
.kpi .value { font-size: 1.65rem; font-weight: 700; margin-top: 4px; }
.card {
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 18px 20px;
  margin-bottom: 18px;
}
.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: end;
}
.field { display: flex; flex-direction: column; gap: 4px; font-size: 0.82rem; color: var(--muted); }
input, select, textarea {
  font: inherit;
  padding: 8px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  background: #fff;
  color: var(--ink);
}
textarea { width: 100%; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.88rem; }
button, .btn {
  display: inline-block;
  padding: 8px 14px;
  border-radius: 6px;
  border: 1px solid transparent;
  background: var(--accent);
  color: #fff;
  font-weight: 600;
  font-size: 0.88rem;
  cursor: pointer;
  text-decoration: none;
}
.btn-secondary { background: #fff; color: var(--ink); border-color: #cbd5e1; }
.btn-good { background: var(--good); color: #fff; }
.btn-warn { background: var(--warn); color: #fff; }
.btn-bad { background: var(--bad); color: #fff; }
table { width: 100%; border-collapse: collapse; font-size: 0.92rem; }
th, td { text-align: left; padding: 11px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }
th { font-size: 0.78rem; text-transform: uppercase; color: var(--muted); letter-spacing: 0.04em; }
tr:hover td { background: #f8fafc; }
.badge {
  display: inline-block;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 0.76rem;
  font-weight: 600;
  background: var(--neutral-bg);
  color: var(--ink);
}
.status-new { background: #e0f2fe; color: #0369a1; }
.status-staged { background: var(--warn-bg); color: var(--warn); }
.status-applied { background: var(--good-bg); color: var(--good); }
.status-skipped { background: var(--neutral-bg); color: var(--muted); }
.status-failed { background: var(--bad-bg); color: var(--bad); }
.ats-external_ats { background: var(--warn-bg); color: var(--warn); }
.ats-portal_easy_apply { background: var(--good-bg); color: var(--good); }
.alert {
  padding: 12px 14px;
  border-radius: 8px;
  margin-bottom: 14px;
  border: 1px solid;
}
.alert-warn { background: var(--warn-bg); border-color: #f59e0b; color: #78350f; }
.grid-2 { display: grid; grid-template-columns: 1.2fr 0.8fr; gap: 18px; }
@media (max-width: 900px) { .grid-2 { grid-template-columns: 1fr; } }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
.chip-match { background: var(--good-bg); color: var(--good); }
.chip-miss { background: var(--bad-bg); color: var(--bad); }
.actions-row { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
pre.desc {
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
  font-size: 0.9rem;
  background: #f8fafc;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px;
  max-height: 360px;
  overflow-y: auto;
}
"""


def _render_layout(title: str, body: str) -> bytes:
    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{_esc(title)} — HK Job Agent</title>
  <style>{BASE_CSS}</style>
</head>
<body>
  <header>
    <div>
      <a href="/">HK Job Agent Review Dashboard</a>
      <div class="sub">JobsDB HK &amp; Indeed HK • Gemini 4 Neon + Local SQLite</div>
    </div>
    <div class="sub">Human-in-the-Loop Gate: verify every field before clicking Submit</div>
  </header>
  <main>
    {body}
  </main>
</body>
</html>"""
    return doc.encode("utf-8")


def _render_index(conn: sqlite3.Connection, query: dict[str, list[str]]) -> bytes:
    stats = tracker.get_stats(conn)
    status_filter = (query.get("status", [""])[0] or "").strip() or None
    portal_filter = (query.get("portal", [""])[0] or "").strip() or None
    apply_filter = (query.get("apply_type", [""])[0] or "").strip() or None
    min_score_raw = (query.get("min_score", [""])[0] or "").strip()
    search_filter = (query.get("search", [""])[0] or "").strip() or None

    min_score: int | None = None
    if min_score_raw.isdigit():
        min_score = int(min_score_raw)

    jobs = tracker.list_jobs(
        conn,
        status=status_filter,
        portal=portal_filter,
        apply_type=apply_filter,
        min_score=min_score,
        search=search_filter,
        limit=250,
    )

    by_st = stats["by_status"]
    avg_disp = f"{stats['avg_fit_score']}/10" if stats["avg_fit_score"] is not None else "—"

    def opt(val: str, label: str, current: str | None) -> str:
        sel = " selected" if val == (current or "") else ""
        return f'<option value="{_esc(val)}"{sel}>{_esc(label)}</option>'

    rows_html = []
    for job in jobs:
        score_disp = f"{job['fit_score']}/10" if job["fit_score"] is not None else "—"
        ats_label = job["apply_type"]
        if job.get("ats_provider"):
            ats_label += f" ({job['ats_provider']})"
        rows_html.append(
            f"""<tr>
              <td><a href="/jobs/{job['id']}"><strong>{_esc(job['title'])}</strong></a><br>
                  <span style="color:#475569">{_esc(job['company'])}</span></td>
              <td><span class="badge">{_esc(job['portal'])}</span></td>
              <td>{_esc(job.get('location') or '—')}</td>
              <td>{_esc(job.get('salary') or '—')}</td>
              <td><span class="badge ats-{_esc(job['apply_type'])}">{_esc(ats_label)}</span></td>
              <td><strong>{_esc(score_disp)}</strong></td>
              <td><span class="badge status-{_esc(job['status'])}">{_esc(job['status'])}</span></td>
              <td>
                <a class="btn btn-secondary" href="/jobs/{job['id']}">Review</a>
                <a class="btn btn-secondary" href="{_safe_http_url(job['job_url'])}" target="_blank" rel="noopener">Open</a>
              </td>
            </tr>"""
        )

    table_body = (
        "\n".join(rows_html)
        if rows_html
        else '<tr><td colspan="8" style="text-align:center;color:#64748b;padding:24px;">No jobs match the current filters.</td></tr>'
    )

    body = f"""
    <section class="kpis">
      <div class="kpi"><div class="label">Total Tracked</div><div class="value">{stats['total']}</div></div>
      <div class="kpi"><div class="label">New</div><div class="value">{by_st['new']}</div></div>
      <div class="kpi"><div class="label">Staged</div><div class="value">{by_st['staged']}</div></div>
      <div class="kpi"><div class="label">Applied</div><div class="value">{by_st['applied']}</div></div>
      <div class="kpi"><div class="label">Skipped</div><div class="value">{by_st['skipped']}</div></div>
      <div class="kpi"><div class="label">Failed</div><div class="value">{by_st['failed']}</div></div>
      <div class="kpi"><div class="label">Avg Fit Score</div><div class="value">{_esc(avg_disp)}</div></div>
    </section>

    <section class="card">
      <form class="filters" method="get" action="/">
        <div class="field">
          <label for="status">Status</label>
          <select id="status" name="status">
            {opt("", "All statuses", status_filter)}
            {opt("new", "New", status_filter)}
            {opt("staged", "Staged", status_filter)}
            {opt("applied", "Applied", status_filter)}
            {opt("skipped", "Skipped", status_filter)}
            {opt("failed", "Failed", status_filter)}
          </select>
        </div>
        <div class="field">
          <label for="portal">Portal</label>
          <select id="portal" name="portal">
            {opt("", "All portals", portal_filter)}
            {opt("jobsdb_hk", "JobsDB HK", portal_filter)}
            {opt("indeed_hk", "Indeed HK", portal_filter)}
          </select>
        </div>
        <div class="field">
          <label for="apply_type">Apply Type</label>
          <select id="apply_type" name="apply_type">
            {opt("", "All types", apply_filter)}
            {opt("portal_easy_apply", "Portal Easy Apply", apply_filter)}
            {opt("external_ats", "External ATS", apply_filter)}
            {opt("unknown", "Unknown", apply_filter)}
          </select>
        </div>
        <div class="field">
          <label for="min_score">Min Score</label>
          <input id="min_score" name="min_score" type="number" min="1" max="10" style="width:90px" value="{_esc(min_score_raw)}" />
        </div>
        <div class="field" style="flex:1;min-width:180px">
          <label for="search">Search</label>
          <input id="search" name="search" type="text" placeholder="Title, company, or district..." value="{_esc(search_filter or '')}" />
        </div>
        <div class="actions-row">
          <button type="submit">Filter</button>
          <a class="btn btn-secondary" href="/">Reset</a>
        </div>
      </form>
    </section>

    <section class="card" style="padding:0;overflow-x:auto">
      <table>
        <thead>
          <tr>
            <th>Role &amp; Company</th>
            <th>Portal</th>
            <th>Location</th>
            <th>Salary</th>
            <th>Apply Type</th>
            <th>Score</th>
            <th>Status</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {table_body}
        </tbody>
      </table>
    </section>
    """
    return _render_layout("Dashboard", body)


def _render_job_detail(
    conn: sqlite3.Connection, job_id: int, apps_dir: Path, saved_notice: str | None = None
) -> tuple[HTTPStatus, bytes]:
    job = tracker.get_job_with_events(conn, job_id)
    if job is None:
        return HTTPStatus.NOT_FOUND, _render_layout(
            "Not Found",
            f'<div class="card"><h2>Job #{job_id} not found</h2><a class="btn btn-secondary" href="/">Back to Dashboard</a></div>',
        )

    packet_content = ""
    packet_label = job.get("application_path") or "(will be created in applications/ on save)"
    try:
        packet_path = _resolve_packet_path(job, apps_dir, create_if_missing=False)
        if packet_path is not None and packet_path.exists():
            packet_content = packet_path.read_text(encoding="utf-8")
        else:
            packet_content = _default_packet_template(job)
    except PermissionError as exc:
        return HTTPStatus.FORBIDDEN, _render_layout(
            "Forbidden",
            f'<div class="card"><h2>{_esc(exc)}</h2><a class="btn btn-secondary" href="/">Back</a></div>',
        )

    ats_banner = ""
    if job["apply_type"] == "external_ats":
        ext_link = (
            f'<a href="{_safe_http_url(job["external_ats_url"])}" target="_blank" rel="noopener">{_esc(job["external_ats_url"])}</a>'
            if job.get("external_ats_url")
            else "Off-site career portal"
        )
        ats_banner = f"""
        <div class="alert alert-warn">
          <strong>External ATS Redirect Detected</strong> ({_esc(job.get('ats_provider') or 'external portal')}): {ext_link}.
          Review carefully and pause before submitting on external forms.
        </div>"""

    notice_html = (
        f'<div class="alert" style="background:#dcfce7;border-color:#16a34a;color:#14532d">{_esc(saved_notice)}</div>'
        if saved_notice
        else ""
    )

    matched = job.get("matched_skills") or []
    missing = job.get("missing_skills") or []
    matched_html = (
        "".join(f'<span class="badge chip-match">{_esc(s)}</span>' for s in matched)
        or '<span style="color:#64748b">None recorded</span>'
    )
    missing_html = (
        "".join(f'<span class="badge chip-miss">{_esc(s)}</span>' for s in missing)
        or '<span style="color:#64748b">None recorded</span>'
    )

    events_html = []
    for ev in job.get("events", []):
        events_html.append(
            f"""<tr>
              <td>{_esc(ev['created_at'])}</td>
              <td><code>{_esc(ev['event_type'])}</code></td>
              <td>{_esc(ev.get('from_status') or '—')} &rarr; {_esc(ev.get('to_status') or '—')}</td>
              <td>{_esc(ev['actor'])}</td>
              <td><code>{_esc(ev.get('resume_version') or '—')}</code></td>
              <td>{_esc(ev.get('notes') or '')}</td>
            </tr>"""
        )
    events_body = (
        "\n".join(events_html)
        if events_html
        else '<tr><td colspan="6" style="color:#64748b">No events yet.</td></tr>'
    )

    score_disp = f"{job['fit_score']}/10" if job["fit_score"] is not None else "Unscored"
    body = f"""
    <div style="margin-bottom:14px">
      <a class="btn btn-secondary" href="/">&larr; Back to Dashboard</a>
    </div>
    {notice_html}
    {ats_banner}

    <section class="card">
      <div style="display:flex;justify-content:space-between;align-items:start;gap:12px;flex-wrap:wrap">
        <div>
          <h1 style="margin:0 0 6px">{_esc(job['title'])}</h1>
          <div style="font-size:1.05rem;color:#334155">
            <strong>{_esc(job['company'])}</strong> &bull; {_esc(job.get('location') or 'Hong Kong')} &bull; {_esc(job.get('salary') or 'Salary not listed')}
          </div>
          <div style="margin-top:8px" class="actions-row">
            <span class="badge">{_esc(job['portal'])}</span>
            <span class="badge status-{_esc(job['status'])}">Status: {_esc(job['status'])}</span>
            <span class="badge">Fit: {_esc(score_disp)}</span>
            <span class="badge ats-{_esc(job['apply_type'])}">{_esc(job['apply_type'])}{f" ({_esc(job['ats_provider'])})" if job.get('ats_provider') else ""}</span>
            <span class="badge">Resume: {_esc(job.get('resume_version') or 'unspecified')}</span>
          </div>
        </div>
        <div class="actions-row">
          <a class="btn" href="{_safe_http_url(job['job_url'])}" target="_blank" rel="noopener">Open Original Listing</a>
        </div>
      </div>
    </section>

    <div class="grid-2">
      <section class="card">
        <h2 style="margin-top:0">Application Packet (Markdown)</h2>
        <div style="font-size:0.84rem;color:#475569;margin-bottom:8px">File: <code>{_esc(packet_label)}</code></div>
        <form method="post" action="/jobs/{job['id']}/packet">
          <textarea id="packet_text" name="packet_text" rows="20">{_esc(packet_content)}</textarea>
          <div class="actions-row" style="margin-top:10px">
            <button type="submit">Save Packet Changes</button>
            <button type="button" class="btn-secondary" onclick="copyPacket()">Copy Packet Text</button>
            <span id="copy_msg" style="font-size:0.85rem;color:#15803d"></span>
          </div>
        </form>
      </section>

      <div>
        <section class="card">
          <h2 style="margin-top:0">Human-in-the-Loop Status</h2>
          <p style="font-size:0.9rem;color:#475569">Confirm only after reviewing or submitting manually on the portal.</p>
          <div class="actions-row" style="margin-bottom:12px">
            <form method="post" action="/jobs/{job['id']}/status">
              <input type="hidden" name="status" value="staged" />
              <button class="btn-warn" type="submit">Mark Staged</button>
            </form>
            <form method="post" action="/jobs/{job['id']}/status">
              <input type="hidden" name="status" value="applied" />
              <button class="btn-good" type="submit">Confirm Applied</button>
            </form>
            <form method="post" action="/jobs/{job['id']}/status">
              <input type="hidden" name="status" value="skipped" />
              <button class="btn-secondary" type="submit">Skip Role</button>
            </form>
          </div>
          <form method="post" action="/jobs/{job['id']}/status" style="display:flex;gap:8px;flex-wrap:wrap">
            <input type="hidden" name="status" value="failed" />
            <input type="text" name="reason" placeholder="Failure reason (e.g. closed / CAPTCHA)..." style="flex:1" />
            <button class="btn-bad" type="submit">Log Failure</button>
          </form>
          {f'<div style="margin-top:10px;font-size:0.86rem;color:#15803d">Applied at: <code>{_esc(job["applied_at"])}</code></div>' if job.get("applied_at") else ""}
          {f'<div style="margin-top:10px;font-size:0.86rem;color:#b91c1c">Last error: {_esc(job["error_reason"])}</div>' if job.get("error_reason") else ""}
        </section>

        <section class="card">
          <h2 style="margin-top:0">Fit Rationale &amp; Skills</h2>
          <p>{_esc(job.get('fit_rationale') or 'Not scored yet.')}</p>
          <div style="margin-bottom:10px">
            <strong style="font-size:0.84rem">Matched Skills</strong>
            <div class="chips">{matched_html}</div>
          </div>
          <div>
            <strong style="font-size:0.84rem">Missing / Gap Skills</strong>
            <div class="chips">{missing_html}</div>
          </div>
        </section>

        <section class="card">
          <h2 style="margin-top:0">Job Description</h2>
          <pre class="desc">{_esc(job.get('job_description') or 'No description stored.')}</pre>
        </section>
      </div>
    </div>

    <section class="card" style="overflow-x:auto">
      <h2 style="margin-top:0">Audit Log</h2>
      <table>
        <thead>
          <tr><th>Timestamp (UTC)</th><th>Event</th><th>Transition</th><th>Actor</th><th>Resume</th><th>Notes</th></tr>
        </thead>
        <tbody>{events_body}</tbody>
      </table>
    </section>

    <script>
      function copyPacket() {{
        const el = document.getElementById('packet_text');
        if (!el) return;
        navigator.clipboard.writeText(el.value).then(() => {{
          document.getElementById('copy_msg').textContent = 'Copied!';
          setTimeout(() => document.getElementById('copy_msg').textContent = '', 2000);
        }});
      }}
    </script>
    """
    return HTTPStatus.OK, _render_layout(f"{job['title']} — {job['company']}", body)


class DashboardHandler(BaseHTTPRequestHandler):
    """HTTP handler wired to local SQLite jobs.db and applications/ folder."""

    server_version = "HKJobAgentDashboard/1.0"

    @property
    def db_path(self) -> Path:
        return self.server.db_path  # type: ignore[attr-defined]

    @property
    def apps_dir(self) -> Path:
        return self.server.apps_dir  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:
        # Keep stdout clean unless errors happen; tests also stay quiet.
        return

    def _send(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, location: str) -> None:
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", location)
        self.end_headers()

    def _read_form(self) -> dict[str, str]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        parsed = parse_qs(raw, keep_blank_values=True)
        return {k: v[0] if v else "" for k, v in parsed.items()}

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        with tracker.connect_db(self.db_path) as conn:
            if path == "/":
                self._send(
                    HTTPStatus.OK,
                    _render_index(conn, query),
                    "text/html; charset=utf-8",
                )
                return

            if path == "/api/stats":
                payload = json.dumps(tracker.get_stats(conn), ensure_ascii=False).encode("utf-8")
                self._send(HTTPStatus.OK, payload, "application/json; charset=utf-8")
                return

            if path == "/api/jobs":
                status = (query.get("status", [""])[0] or "").strip() or None
                portal = (query.get("portal", [""])[0] or "").strip() or None
                jobs = tracker.list_jobs(conn, status=status, portal=portal)
                payload = json.dumps(jobs, ensure_ascii=False).encode("utf-8")
                self._send(HTTPStatus.OK, payload, "application/json; charset=utf-8")
                return

            if path.startswith("/jobs/"):
                tail = path[len("/jobs/") :].strip("/")
                if tail.isdigit():
                    saved = "Packet saved." if query.get("saved", [""])[0] == "1" else None
                    status, body = _render_job_detail(conn, int(tail), self.apps_dir, saved_notice=saved)
                    self._send(status, body, "text/html; charset=utf-8")
                    return

        self._send(
            HTTPStatus.NOT_FOUND,
            _render_layout("Not Found", '<div class="card"><h2>Page not found</h2><a class="btn btn-secondary" href="/">Home</a></div>'),
            "text/html; charset=utf-8",
        )

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]

        if len(parts) == 3 and parts[0] == "jobs" and parts[1].isdigit():
            job_id = int(parts[1])
            action = parts[2]
            form = self._read_form()

            with tracker.connect_db(self.db_path) as conn:
                job = tracker.get_job_with_events(conn, job_id)
                if job is None:
                    self._send(
                        HTTPStatus.NOT_FOUND,
                        _render_layout("Not Found", '<div class="card"><h2>Job not found</h2></div>'),
                        "text/html; charset=utf-8",
                    )
                    return

                if action == "packet":
                    try:
                        packet_path = _resolve_packet_path(job, self.apps_dir, create_if_missing=True)
                    except PermissionError as exc:
                        self._send(
                            HTTPStatus.FORBIDDEN,
                            _render_layout("Forbidden", f'<div class="card"><h2>{_esc(exc)}</h2></div>'),
                            "text/html; charset=utf-8",
                        )
                        return
                    assert packet_path is not None
                    packet_text = form.get("packet_text", "")
                    packet_path.parent.mkdir(parents=True, exist_ok=True)
                    packet_path.write_text(packet_text, encoding="utf-8")

                    try:
                        stored_path = str(packet_path.relative_to(self.apps_dir.resolve().parent))
                    except ValueError:
                        stored_path = str(packet_path)

                    conn.execute(
                        "UPDATE jobs SET application_path = ?, updated_at = ? WHERE id = ?",
                        (stored_path, tracker.utcnow_iso(), job_id),
                    )
                    tracker._log_event(
                        conn,
                        job_id=job_id,
                        event_type="packet_edited",
                        from_status=job["status"],
                        to_status=job["status"],
                        actor="dashboard",
                        resume_version=job.get("resume_version"),
                        notes=f"Updated {stored_path}",
                    )
                    self._redirect(f"/jobs/{job_id}?saved=1")
                    return

                if action == "status":
                    to_status = form.get("status", "").strip()
                    reason = form.get("reason", "").strip() or None
                    if to_status not in tracker.ALLOWED_STATUSES:
                        self._send(
                            HTTPStatus.BAD_REQUEST,
                            _render_layout("Invalid Status", '<div class="card"><h2>Invalid status</h2></div>'),
                            "text/html; charset=utf-8",
                        )
                        return
                    tracker.mark_job_status(
                        conn,
                        job_id=job_id,
                        to_status=to_status,
                        actor="dashboard",
                        error_reason=reason,
                    )
                    self._redirect(f"/jobs/{job_id}")
                    return

        self._send(
            HTTPStatus.NOT_FOUND,
            _render_layout("Not Found", '<div class="card"><h2>Endpoint not found</h2></div>'),
            "text/html; charset=utf-8",
        )


def create_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    db_path: str | Path = "jobs.db",
    apps_dir: str | Path = "applications",
) -> ThreadingHTTPServer:
    """Create and configure the local review HTTP server."""
    tracker.init_db(db_path)
    Path(apps_dir).mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((host, port), DashboardHandler)
    server.db_path = Path(db_path)  # type: ignore[attr-defined]
    server.apps_dir = Path(apps_dir)  # type: ignore[attr-defined]
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Launch the local HK Job Agent review dashboard.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument("--db", default="jobs.db", help="Path to SQLite jobs.db")
    parser.add_argument("--apps-dir", default="applications", help="Path to applications folder")
    args = parser.parse_args(argv)

    server = create_server(
        host=args.host,
        port=args.port,
        db_path=args.db,
        apps_dir=args.apps_dir,
    )
    bound_host, bound_port = server.server_address
    print(f"HK Job Agent Review Dashboard running at http://{bound_host}:{bound_port}")
    print(f"Database: {Path(args.db).resolve()} | Packets: {Path(args.apps_dir).resolve()}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
