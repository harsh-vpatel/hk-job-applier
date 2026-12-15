#!/usr/bin/env python3
"""Zero-dependency SQLite tracker and normalizer for JobsDB HK and Indeed HK.

Uses Python 3.12 standard library only. Designed to keep database mutations
deterministic when driven by Gemini 4 Neon / Orchestrator (Neon) or manually.
"""

from __future__ import annotations

import argparse
import csv
import email
import hashlib
import json
import re
import sqlite3
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from email import policy
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

ALLOWED_PORTALS = ("jobsdb_hk", "indeed_hk")
ALLOWED_APPLY_TYPES = ("portal_easy_apply", "external_ats", "unknown")
ALLOWED_STATUSES = ("new", "staged", "applied", "skipped", "failed")

ATS_PROVIDER_DOMAINS: dict[str, str] = {
    "myworkdayjobs.com": "workday",
    "workday.com": "workday",
    "greenhouse.io": "greenhouse",
    "lever.co": "lever",
    "smartrecruiters.com": "smartrecruiters",
    "bamboohr.com": "bamboohr",
    "icims.com": "icims",
    "taleo.net": "taleo",
    "successfactors.com": "successfactors",
    "successfactors.eu": "successfactors",
    "ashbyhq.com": "ashby",
}

TRACKING_QUERY_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "from",
    "tk",
    "vjs",
    "advn",
    "sjdu",
    "type",
    "ref",
    "trackingid",
    "sol",
}

HK_CORP_SUFFIXES = {
    "limited",
    "ltd",
    "co",
    "inc",
    "corp",
    "corporation",
    "hk",
    "hong",
    "kong",
    "asia",
    "pte",
    "llc",
}

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    portal TEXT NOT NULL CHECK(portal IN ('jobsdb_hk', 'indeed_hk')),
    external_job_id TEXT,
    job_url TEXT NOT NULL UNIQUE,
    dedup_fingerprint TEXT NOT NULL,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    location TEXT,
    salary TEXT,
    salary_min_hkd INTEGER,
    salary_max_hkd INTEGER,
    job_description TEXT,
    apply_type TEXT NOT NULL DEFAULT 'unknown'
        CHECK(apply_type IN ('portal_easy_apply', 'external_ats', 'unknown')),
    external_ats_url TEXT,
    ats_provider TEXT,
    fit_score INTEGER CHECK(fit_score IS NULL OR (fit_score BETWEEN 1 AND 10)),
    fit_rationale TEXT,
    matched_skills TEXT,
    missing_skills TEXT,
    application_path TEXT,
    resume_version TEXT,
    status TEXT NOT NULL DEFAULT 'new'
        CHECK(status IN ('new', 'staged', 'applied', 'skipped', 'failed')),
    error_reason TEXT,
    discovered_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    applied_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_jobs_portal_ext_id
    ON jobs(portal, external_job_id);
CREATE INDEX IF NOT EXISTS idx_jobs_fingerprint
    ON jobs(dedup_fingerprint);
CREATE INDEX IF NOT EXISTS idx_jobs_status_score
    ON jobs(status, fit_score DESC);

CREATE TABLE IF NOT EXISTS application_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT,
    actor TEXT NOT NULL DEFAULT 'cli',
    resume_version TEXT,
    notes TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_application_events_job_id
    ON application_events(job_id);
"""


def utcnow_iso() -> str:
    """Return current UTC ISO-8601 timestamp string."""
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def slugify(text: str, max_len: int = 40) -> str:
    """Convert text into a safe lowercase filename slug."""
    cleaned = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return (cleaned[:max_len].strip("_")) or "item"


def canonicalize_job_url(
    url: str, portal_hint: str | None = None
) -> tuple[str, str, str | None]:
    """Canonicalize a JobsDB HK or Indeed HK URL.

    Returns (canonical_url, portal, external_job_id).
    Raises ValueError for unsupported domains unless portal_hint is valid.
    """
    raw = (url or "").strip()
    if not raw:
        raise ValueError("Job URL cannot be empty.")

    if not re.match(r"^https?://", raw, re.IGNORECASE):
        raw = "https://" + raw.lstrip("/")

    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError(f"Invalid job URL '{url}'.")

    # Detect portal from hostname first
    if host.endswith("jobsdb.com"):
        portal = "jobsdb_hk"
        match = re.search(r"/job/(?:[^/]*?-)?(\d+)(?:/|$)", parsed.path)
        if match:
            ext_id = match.group(1)
            return f"https://hk.jobsdb.com/job/{ext_id}", portal, ext_id

        clean_path = parsed.path.rstrip("/") or "/"
        return f"https://hk.jobsdb.com{clean_path}", portal, None

    if host.endswith("indeed.com"):
        portal = "indeed_hk"
        query_pairs = dict(parse_qsl(parsed.query, keep_blank_values=False))
        jk = query_pairs.get("jk") or query_pairs.get("vjk")
        if jk:
            ext_id = jk.strip()
            return f"https://hk.indeed.com/viewjob?jk={ext_id}", portal, ext_id

        filtered_query = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if k.lower() not in TRACKING_QUERY_PARAMS
        ]
        clean_query = urlencode(sorted(filtered_query))
        clean_path = parsed.path or "/jobs"
        canonical = urlunparse(("https", "hk.indeed.com", clean_path, "", clean_query, ""))
        return canonical, portal, None

    if portal_hint in ALLOWED_PORTALS:
        filtered_query = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if k.lower() not in TRACKING_QUERY_PARAMS
        ]
        canonical = urlunparse(
            (
                parsed.scheme.lower() or "https",
                host,
                parsed.path or "/",
                "",
                urlencode(sorted(filtered_query)),
                "",
            )
        )
        return canonical, portal_hint, None

    raise ValueError(
        f"Unsupported job portal domain '{host}' for URL '{url}'. "
        f"Expected hk.jobsdb.com or hk.indeed.com."
    )


def _normalize_company_name(company: str) -> str:
    text = company.lower().strip()
    text = re.sub(r"\bhong\s+kong\b", " ", text)
    text = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", text)
    tokens = [tok for tok in text.split() if tok not in HK_CORP_SUFFIXES]
    if not tokens:
        # Fallback if company name consisted only of generic words
        tokens = text.split()
    return " ".join(tokens)


def _normalize_title(title: str) -> str:
    text = title.lower().strip()
    text = re.sub(r"\bhong\s+kong\b", " ", text)
    text = re.sub(r"\(\s*hk\s*\)", " ", text)
    text = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", text)
    return " ".join(text.split())


def compute_dedup_fingerprint(portal: str, company: str, title: str) -> str:
    """Compute a stable SHA-256 fingerprint across normalized portal, company, and title."""
    company_norm = _normalize_company_name(company)
    title_norm = _normalize_title(title)
    payload = f"{portal}|{company_norm}|{title_norm}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def parse_hkd_salary(salary_text: str | None) -> tuple[int | None, int | None]:
    """Parse HKD salary strings into monthly (min_hkd, max_hkd).

    Supports monthly formats (e.g., 'HK$45,000 - HK$60,000/month', '45k-60k', 'HK$55K+')
    and normalizes annual figures ('HK$720,000/year', 'p.a.') by dividing by 12.
    Ignores hourly/daily/weekly rates to avoid skewing monthly filters.
    """
    if not salary_text:
        return None, None

    text = salary_text.strip()
    lowered = text.lower()
    if any(unit in lowered for unit in ("/hour", "per hour", "/hr", "/day", "per day", "/week")):
        return None, None

    is_annual = any(
        marker in lowered
        for marker in ("/year", "per year", "per annum", "p.a.", "/yr", "annual")
    )

    pattern = re.compile(
        r"(?:hk\$|hkd|\$)?\s*(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*([kKmM]?)",
        re.IGNORECASE,
    )
    amounts: list[int] = []
    for match in pattern.finditer(text):
        num_str, suffix = match.group(1), match.group(2).lower()
        raw_val = float(num_str.replace(",", ""))
        if suffix == "k":
            val = int(round(raw_val * 1000))
        elif suffix == "m":
            val = int(round(raw_val * 1_000_000))
        else:
            val = int(round(raw_val))

        # Ignore small bare numbers like "13" in "13th month" or "5 days"
        if val < 1000 and not suffix:
            continue
        amounts.append(val)

    if not amounts:
        return None, None

    min_val = min(amounts)
    max_val = max(amounts) if len(amounts) > 1 else None

    if is_annual:
        min_val = int(round(min_val / 12))
        if max_val is not None:
            max_val = int(round(max_val / 12))

    return min_val, max_val


def classify_apply_type(
    apply_type_hint: str | None = None,
    external_ats_url: str | None = None,
) -> tuple[str, str | None]:
    """Classify portal Easy Apply vs external ATS redirect and detect ATS provider."""
    ext_url = (external_ats_url or "").strip()
    if ext_url:
        parsed = urlparse(ext_url if "://" in ext_url else f"https://{ext_url}")
        host = (parsed.hostname or "").lower()
        provider: str | None = None
        for domain, name in ATS_PROVIDER_DOMAINS.items():
            if host == domain or host.endswith(f".{domain}"):
                provider = name
                break
        if not host.endswith("jobsdb.com") and not host.endswith("indeed.com"):
            return "external_ats", provider

    hint = (apply_type_hint or "unknown").strip().lower()
    if hint in ALLOWED_APPLY_TYPES:
        return hint, None
    return "unknown", None


@contextmanager
def connect_db(db_path: str | Path) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection with foreign keys enabled and dict-like rows."""
    path = Path(db_path)
    if str(db_path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str | Path) -> Path:
    """Initialize jobs.db schema and indexes if they do not exist."""
    with connect_db(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
    return Path(db_path)


def _log_event(
    conn: sqlite3.Connection,
    *,
    job_id: int,
    event_type: str,
    from_status: str | None = None,
    to_status: str | None = None,
    actor: str = "cli",
    resume_version: str | None = None,
    notes: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO application_events
            (job_id, event_type, from_status, to_status, actor, resume_version, notes, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (job_id, event_type, from_status, to_status, actor, resume_version, notes, utcnow_iso()),
    )


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    for json_col in ("matched_skills", "missing_skills"):
        raw = data.get(json_col)
        if isinstance(raw, str):
            try:
                data[json_col] = json.loads(raw)
            except json.JSONDecodeError:
                data[json_col] = []
        elif raw is None:
            data[json_col] = []
    return data


def find_duplicate(
    conn: sqlite3.Connection,
    *,
    portal: str,
    job_url: str,
    external_job_id: str | None,
    dedup_fingerprint: str,
) -> tuple[sqlite3.Row | None, str | None]:
    """Check canonical job_url, (portal, external_job_id), and repost fingerprint."""
    row = conn.execute("SELECT * FROM jobs WHERE job_url = ?", (job_url,)).fetchone()
    if row is not None:
        return row, "job_url"

    if external_job_id:
        row = conn.execute(
            "SELECT * FROM jobs WHERE portal = ? AND external_job_id = ?",
            (portal, external_job_id),
        ).fetchone()
        if row is not None:
            return row, "portal_external_job_id"

    row = conn.execute(
        "SELECT * FROM jobs WHERE dedup_fingerprint = ?",
        (dedup_fingerprint,),
    ).fetchone()
    if row is not None:
        return row, "company_title_fingerprint"

    return None, None


def upsert_job(
    conn: sqlite3.Connection,
    *,
    job_url: str,
    title: str,
    company: str,
    portal: str | None = None,
    location: str | None = None,
    salary: str | None = None,
    job_description: str | None = None,
    apply_type: str | None = None,
    external_ats_url: str | None = None,
    actor: str = "cli",
) -> dict[str, Any]:
    """Insert a normalized HK job or skip/enrich an existing duplicate."""
    portal_hint = portal.strip().lower() if portal else None
    if portal_hint and portal_hint not in ALLOWED_PORTALS:
        raise ValueError(f"Unsupported portal '{portal_hint}'. Allowed: {ALLOWED_PORTALS}")

    canonical_url, detected_portal, ext_id = canonicalize_job_url(job_url, portal_hint=portal_hint)
    clean_title = (title or "").strip() or "Untitled Role"
    clean_company = (company or "").strip() or "Unknown Company"
    fingerprint = compute_dedup_fingerprint(detected_portal, clean_company, clean_title)

    sal_min, sal_max = parse_hkd_salary(salary)
    resolved_apply_type, ats_provider = classify_apply_type(apply_type, external_ats_url)
    ext_ats_clean = (external_ats_url or "").strip() or None

    existing, dedup_reason = find_duplicate(
        conn,
        portal=detected_portal,
        job_url=canonical_url,
        external_job_id=ext_id,
        dedup_fingerprint=fingerprint,
    )

    now = utcnow_iso()
    if existing is not None:
        updates: dict[str, Any] = {}
        if not existing["job_description"] and job_description:
            updates["job_description"] = job_description.strip()
        if not existing["salary"] and salary:
            updates["salary"] = salary.strip()
            updates["salary_min_hkd"] = sal_min
            updates["salary_max_hkd"] = sal_max
        if not existing["location"] and location:
            updates["location"] = location.strip()
        if existing["apply_type"] == "unknown" and resolved_apply_type != "unknown":
            updates["apply_type"] = resolved_apply_type
            updates["external_ats_url"] = ext_ats_clean or existing["external_ats_url"]
            updates["ats_provider"] = ats_provider or existing["ats_provider"]
        if (
            existing["title"] == "Untitled Role"
            and clean_title != "Untitled Role"
        ):
            updates["title"] = clean_title
        if (
            existing["company"] == "Unknown Company"
            and clean_company != "Unknown Company"
        ):
            updates["company"] = clean_company
        if "title" in updates or "company" in updates:
            updates["dedup_fingerprint"] = compute_dedup_fingerprint(
                existing["portal"],
                updates.get("company", existing["company"]),
                updates.get("title", existing["title"]),
            )

        if updates:
            updates["updated_at"] = now
            set_clause = ", ".join(f"{col} = ?" for col in updates)
            conn.execute(
                f"UPDATE jobs SET {set_clause} WHERE id = ?",
                [*updates.values(), existing["id"]],
            )
            _log_event(
                conn,
                job_id=existing["id"],
                event_type="enriched",
                from_status=existing["status"],
                to_status=existing["status"],
                actor=actor,
                resume_version=existing["resume_version"],
                notes=f"Enriched sparse duplicate ({dedup_reason})",
            )
            refreshed = conn.execute("SELECT * FROM jobs WHERE id = ?", (existing["id"],)).fetchone()
            assert refreshed is not None
            return {
                "created": False,
                "enriched": True,
                "dedup_reason": dedup_reason,
                "job": _row_to_dict(refreshed),
            }

        return {
            "created": False,
            "enriched": False,
            "dedup_reason": dedup_reason,
            "job": _row_to_dict(existing),
        }

    cursor = conn.execute(
        """
        INSERT INTO jobs (
            portal, external_job_id, job_url, dedup_fingerprint,
            title, company, location, salary, salary_min_hkd, salary_max_hkd,
            job_description, apply_type, external_ats_url, ats_provider,
            status, discovered_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)
        """,
        (
            detected_portal,
            ext_id,
            canonical_url,
            fingerprint,
            clean_title,
            clean_company,
            location.strip() if location else None,
            salary.strip() if salary else None,
            sal_min,
            sal_max,
            job_description.strip() if job_description else None,
            resolved_apply_type,
            ext_ats_clean,
            ats_provider,
            now,
            now,
        ),
    )
    new_id = int(cursor.lastrowid)
    _log_event(
        conn,
        job_id=new_id,
        event_type="discovered",
        from_status=None,
        to_status="new",
        actor=actor,
        notes=f"Portal={detected_portal}, apply_type={resolved_apply_type}",
    )
    created_row = conn.execute("SELECT * FROM jobs WHERE id = ?", (new_id,)).fetchone()
    assert created_row is not None
    return {
        "created": True,
        "enriched": False,
        "dedup_reason": None,
        "job": _row_to_dict(created_row),
    }


def list_jobs(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    portal: str | None = None,
    apply_type: str | None = None,
    min_score: int | None = None,
    search: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """List tracked jobs ordered by fit score (desc) then newest first."""
    clauses: list[str] = []
    params: list[Any] = []

    if status:
        clauses.append("status = ?")
        params.append(status)
    if portal:
        clauses.append("portal = ?")
        params.append(portal)
    if apply_type:
        clauses.append("apply_type = ?")
        params.append(apply_type)
    if min_score is not None:
        clauses.append("fit_score >= ?")
        params.append(min_score)
    if search and search.strip():
        like = f"%{search.strip()}%"
        clauses.append("(title LIKE ? OR company LIKE ? OR COALESCE(location, '') LIKE ?)")
        params.extend([like, like, like])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT * FROM jobs
        {where_sql}
        ORDER BY
            CASE WHEN fit_score IS NULL THEN 1 ELSE 0 END ASC,
            fit_score DESC,
            id DESC
        LIMIT ?
    """
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    return [_row_to_dict(r) for r in rows]


def get_job_with_events(conn: sqlite3.Connection, job_id: int) -> dict[str, Any] | None:
    """Fetch a single job row and its chronological audit events."""
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        return None
    job = _row_to_dict(row)
    events = conn.execute(
        "SELECT * FROM application_events WHERE job_id = ? ORDER BY id DESC",
        (job_id,),
    ).fetchall()
    job["events"] = [dict(e) for e in events]
    return job


def _render_staging_packet(
    *,
    job: dict[str, Any],
    fit_score: int | None,
    fit_rationale: str | None,
    matched_skills: list[str],
    missing_skills: list[str],
    tailored_summary: str | None,
    cover_letter: str | None,
    screening_answers: dict[str, str],
    resume_version: str | None,
) -> str:
    lines = [
        f"# Application Packet #{job['id']}: {job['title']} — {job['company']}",
        "",
        "## Job Overview",
        f"- **Portal:** `{job['portal']}`",
        f"- **Canonical URL:** {job['job_url']}",
        f"- **Location:** {job.get('location') or 'N/A'}",
        f"- **Salary:** {job.get('salary') or 'N/A'}",
        f"- **Apply Type:** `{job.get('apply_type', 'unknown')}`"
        + (f" ({job['ats_provider']})" if job.get("ats_provider") else ""),
    ]
    if job.get("external_ats_url"):
        lines.append(f"- **External ATS URL:** {job['external_ats_url']}")
    lines.extend(
        [
            f"- **Resume Version:** `{resume_version or job.get('resume_version') or 'unspecified'}`",
            f"- **Fit Score:** `{fit_score}/10`" if fit_score is not None else "- **Fit Score:** `N/A`",
            "",
            "## Fit Assessment",
            fit_rationale.strip() if fit_rationale else "_No rationale provided._",
            "",
            f"- **Matched Skills:** {', '.join(matched_skills) if matched_skills else 'None recorded'}",
            f"- **Missing / Gap Skills:** {', '.join(missing_skills) if missing_skills else 'None'}",
            "",
            "## Tailored Summary",
            tailored_summary.strip() if tailored_summary else "_No tailored summary provided._",
            "",
            "## Cover Letter",
            cover_letter.strip() if cover_letter else "_No cover letter provided._",
            "",
            "## Screening Answers",
        ]
    )
    if screening_answers:
        for question, answer in screening_answers.items():
            lines.append(f"- **{question}:** {answer}")
    else:
        lines.append("_No screening answers provided._")

    lines.extend(
        [
            "",
            "---",
            "> **Human-in-the-Loop Reminder:** Verify all fields and attachments before clicking Submit.",
            "",
        ]
    )
    return "\n".join(lines)


def stage_job(
    conn: sqlite3.Connection,
    *,
    job_id: int,
    applications_dir: str | Path = "applications",
    score: int | None = None,
    rationale: str | None = None,
    matched_skills: list[str] | None = None,
    missing_skills: list[str] | None = None,
    summary: str | None = None,
    cover_letter: str | None = None,
    screening_answers: dict[str, str] | None = None,
    resume_version: str | None = None,
    status: str = "staged",
    actor: str = "neon",
    force: bool = False,
) -> dict[str, Any]:
    """Score a job (1-10), write a Markdown packet in applications/, and update status."""
    if status not in ALLOWED_STATUSES:
        raise ValueError(f"Invalid status '{status}'. Allowed: {ALLOWED_STATUSES}")
    if score is not None and not (1 <= score <= 10):
        raise ValueError("fit_score must be an integer between 1 and 10.")

    existing = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if existing is None:
        raise LookupError(f"Job #{job_id} not found.")

    if existing["status"] == "applied" and not force:
        raise ValueError(
            f"Refusing to overwrite already-applied job #{job_id}. Pass --force to override."
        )

    job_dict = _row_to_dict(existing)
    final_score = score if score is not None else job_dict.get("fit_score")
    final_rationale = rationale if rationale is not None else job_dict.get("fit_rationale")
    final_matched = (
        matched_skills if matched_skills is not None else (job_dict.get("matched_skills") or [])
    )
    final_missing = (
        missing_skills if missing_skills is not None else (job_dict.get("missing_skills") or [])
    )
    final_resume = resume_version if resume_version is not None else job_dict.get("resume_version")

    has_draft_content = any(
        x is not None for x in (summary, cover_letter, screening_answers)
    )
    packet_rel_or_path = job_dict.get("application_path")

    if status == "staged" or has_draft_content:
        apps_root = Path(applications_dir)
        apps_root.mkdir(parents=True, exist_ok=True)
        filename = (
            f"{job_id:04d}_{slugify(job_dict['company'], 24)}_{slugify(job_dict['title'], 32)}.md"
        )
        packet_path = apps_root / filename
        packet_md = _render_staging_packet(
            job=job_dict,
            fit_score=final_score,
            fit_rationale=final_rationale,
            matched_skills=final_matched,
            missing_skills=final_missing,
            tailored_summary=summary,
            cover_letter=cover_letter,
            screening_answers=screening_answers or {},
            resume_version=final_resume,
        )
        packet_path.write_text(packet_md, encoding="utf-8")
        packet_rel_or_path = str(packet_path)

    now = utcnow_iso()
    conn.execute(
        """
        UPDATE jobs
        SET fit_score = ?,
            fit_rationale = ?,
            matched_skills = ?,
            missing_skills = ?,
            application_path = ?,
            resume_version = ?,
            status = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (
            final_score,
            final_rationale,
            json.dumps(final_matched, ensure_ascii=False),
            json.dumps(final_missing, ensure_ascii=False),
            packet_rel_or_path,
            final_resume,
            status,
            now,
            job_id,
        ),
    )
    _log_event(
        conn,
        job_id=job_id,
        event_type="staged" if status == "staged" else f"status_{status}",
        from_status=existing["status"],
        to_status=status,
        actor=actor,
        resume_version=final_resume,
        notes=f"score={final_score}, packet={packet_rel_or_path or 'none'}",
    )
    updated = get_job_with_events(conn, job_id)
    assert updated is not None
    return updated


def mark_job_status(
    conn: sqlite3.Connection,
    *,
    job_id: int,
    to_status: str,
    actor: str = "cli",
    error_reason: str | None = None,
) -> dict[str, Any]:
    """Transition job status and record applied_at / error_reason + audit event."""
    if to_status not in ALLOWED_STATUSES:
        raise ValueError(f"Invalid status '{to_status}'. Allowed: {ALLOWED_STATUSES}")

    existing = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if existing is None:
        raise LookupError(f"Job #{job_id} not found.")

    now = utcnow_iso()
    applied_at = existing["applied_at"]
    resolved_error = existing["error_reason"]

    if to_status == "applied":
        applied_at = applied_at or now
        resolved_error = None
    elif to_status == "failed":
        resolved_error = (error_reason or "").strip() or "Unspecified failure"
    elif error_reason is not None:
        resolved_error = error_reason.strip() or None

    conn.execute(
        """
        UPDATE jobs
        SET status = ?,
            error_reason = ?,
            applied_at = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (to_status, resolved_error, applied_at, now, job_id),
    )
    _log_event(
        conn,
        job_id=job_id,
        event_type=f"status_{to_status}",
        from_status=existing["status"],
        to_status=to_status,
        actor=actor,
        resume_version=existing["resume_version"],
        notes=resolved_error,
    )
    updated = get_job_with_events(conn, job_id)
    assert updated is not None
    return updated


def get_stats(conn: sqlite3.Connection) -> dict[str, Any]:
    """Return status counts, portal breakdown, and average fit score."""
    by_status = {s: 0 for s in ALLOWED_STATUSES}
    for row in conn.execute("SELECT status, COUNT(*) AS cnt FROM jobs GROUP BY status").fetchall():
        by_status[row["status"]] = int(row["cnt"])

    by_portal = {p: 0 for p in ALLOWED_PORTALS}
    for row in conn.execute("SELECT portal, COUNT(*) AS cnt FROM jobs GROUP BY portal").fetchall():
        by_portal[row["portal"]] = int(row["cnt"])

    avg_row = conn.execute("SELECT AVG(fit_score) AS avg_score FROM jobs").fetchone()
    avg_score = (
        round(float(avg_row["avg_score"]), 2)
        if avg_row and avg_row["avg_score"] is not None
        else None
    )

    return {
        "total": sum(by_status.values()),
        "by_status": by_status,
        "by_portal": by_portal,
        "avg_fit_score": avg_score,
    }


def _extract_first(record: dict[str, Any], *keys: str) -> str | None:
    lowered = {str(k).strip().lower(): v for k, v in record.items()}
    for key in keys:
        val = lowered.get(key.lower())
        if val is not None and str(val).strip():
            return str(val).strip()
    return None


def import_records(
    conn: sqlite3.Connection,
    records: list[dict[str, Any]],
    *,
    actor: str = "importer",
) -> dict[str, Any]:
    """Upsert a list of normalized/raw job dicts and return counts."""
    inserted = 0
    enriched = 0
    duplicates_skipped = 0
    errors: list[str] = []

    for idx, rec in enumerate(records, start=1):
        url = _extract_first(rec, "job_url", "url", "link")
        if not url:
            errors.append(f"Row {idx}: missing job_url/url")
            continue

        title = _extract_first(rec, "title", "job_title", "role") or "Untitled Role"
        company = _extract_first(rec, "company", "company_name", "employer") or "Unknown Company"
        portal = _extract_first(rec, "portal", "source")
        location = _extract_first(rec, "location", "district")
        salary = _extract_first(rec, "salary", "salary_text", "compensation")
        desc = _extract_first(rec, "job_description", "description", "summary")
        apply_type = _extract_first(rec, "apply_type")
        ext_ats = _extract_first(rec, "external_ats_url", "ats_url", "apply_url")

        try:
            res = upsert_job(
                conn,
                portal=portal,
                job_url=url,
                title=title,
                company=company,
                location=location,
                salary=salary,
                job_description=desc,
                apply_type=apply_type,
                external_ats_url=ext_ats,
                actor=actor,
            )
            if res["created"]:
                inserted += 1
            else:
                duplicates_skipped += 1
                if res["enriched"]:
                    enriched += 1
        except ValueError as exc:
            errors.append(f"Row {idx} ({url}): {exc}")

    return {
        "inserted": inserted,
        "duplicates_skipped": duplicates_skipped,
        "enriched": enriched,
        "errors": errors,
    }


def import_json_file(conn: sqlite3.Connection, file_path: str | Path) -> dict[str, Any]:
    """Import jobs from a JSON file (list of dicts or {'jobs': [...]})"""
    payload = json.loads(Path(file_path).read_text(encoding="utf-8"))
    if isinstance(payload, dict) and isinstance(payload.get("jobs"), list):
        records = payload["jobs"]
    elif isinstance(payload, list):
        records = payload
    else:
        raise ValueError("JSON file must contain an array of job objects or {'jobs': [...]}.")
    return import_records(conn, records, actor="import_json")


def import_csv_file(conn: sqlite3.Connection, file_path: str | Path) -> dict[str, Any]:
    """Import jobs from a CSV file with flexible column aliases."""
    with Path(file_path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        records = [dict(row) for row in reader]
    return import_records(conn, records, actor="import_csv")


def import_urls_file(conn: sqlite3.Connection, file_path: str | Path) -> dict[str, Any]:
    """Import jobs from a line-separated file of JobsDB HK / Indeed HK URLs."""
    records: list[dict[str, Any]] = []
    for line in Path(file_path).read_text(encoding="utf-8").splitlines():
        cleaned = line.strip()
        if cleaned and not cleaned.startswith("#"):
            records.append({"job_url": cleaned})
    return import_records(conn, records, actor="import_urls")


class _AnchorExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._current_href: str | None = None
        self._current_text: list[str] = []
        self.links: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "a":
            attr_map = dict(attrs)
            href = attr_map.get("href")
            if href:
                self._current_href = href.strip()
                self._current_text = []

    def handle_data(self, data: str) -> None:
        if self._current_href is not None:
            self._current_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._current_href is not None:
            label = " ".join("".join(self._current_text).split())
            self.links.append((self._current_href, label))
            self._current_href = None
            self._current_text = []


def _parse_anchor_label(label: str) -> tuple[str, str]:
    clean = label.strip()
    if not clean or clean.lower() in {"view job", "apply", "apply now", "see job", "details"}:
        return "Untitled Role", "Unknown Company"
    for sep in (" — ", " - ", " | ", " at "):
        if sep in clean:
            left, right = clean.split(sep, 1)
            if left.strip() and right.strip():
                return left.strip(), right.strip()
    return clean, "Unknown Company"


def _is_hk_portal_job_url(url: str) -> bool:
    lowered = url.lower()
    if "jobsdb.com" in lowered and "/job/" in lowered:
        return True
    if "indeed.com" in lowered and ("jk=" in lowered or "/viewjob" in lowered):
        return True
    return False


def import_email_file(conn: sqlite3.Connection, file_path: str | Path) -> dict[str, Any]:
    """Extract JobsDB HK / Indeed HK job links from a saved .eml or .html alert file."""
    path = Path(file_path)
    raw_bytes = path.read_bytes()

    html_parts: list[str] = []
    text_parts: list[str] = []

    if path.suffix.lower() in {".html", ".htm"}:
        html_parts.append(raw_bytes.decode("utf-8", errors="replace"))
    else:
        msg = email.message_from_bytes(raw_bytes, policy=policy.default)
        if msg.is_multipart():
            for part in msg.walk():
                ctype = part.get_content_type()
                if ctype == "text/html":
                    html_parts.append(part.get_content())
                elif ctype == "text/plain":
                    text_parts.append(part.get_content())
        else:
            ctype = msg.get_content_type()
            content = msg.get_content()
            if isinstance(content, bytes):
                content = content.decode("utf-8", errors="replace")
            if ctype == "text/html":
                html_parts.append(content)
            else:
                text_parts.append(content)

    extracted: dict[str, dict[str, Any]] = {}

    for html_body in html_parts:
        parser = _AnchorExtractor()
        parser.feed(html_body)
        for href, label in parser.links:
            if not _is_hk_portal_job_url(href):
                continue
            try:
                canon, portal, _ = canonicalize_job_url(href)
            except ValueError:
                continue
            title, company = _parse_anchor_label(label)
            existing = extracted.get(canon)
            if existing is None or (
                existing["title"] == "Untitled Role" and title != "Untitled Role"
            ):
                extracted[canon] = {
                    "portal": portal,
                    "job_url": canon,
                    "title": title,
                    "company": company,
                }

    url_regex = re.compile(r"https?://[^\s<>\"')]+", re.IGNORECASE)
    for body in [*text_parts, *html_parts]:
        for match in url_regex.finditer(body):
            candidate = match.group(0).rstrip(".,;:")
            if not _is_hk_portal_job_url(candidate):
                continue
            try:
                canon, portal, _ = canonicalize_job_url(candidate)
            except ValueError:
                continue
            extracted.setdefault(
                canon,
                {
                    "portal": portal,
                    "job_url": canon,
                    "title": "Untitled Role",
                    "company": "Unknown Company",
                },
            )

    return import_records(conn, list(extracted.values()), actor="import_email")


def _parse_comma_list(raw: str | None) -> list[str] | None:
    if raw is None:
        return None
    return [item.strip() for item in raw.split(",") if item.strip()]


def build_arg_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--db",
        default=argparse.SUPPRESS,
        help="Path to SQLite database (default: jobs.db)",
    )
    common.add_argument(
        "--apps-dir",
        default=argparse.SUPPRESS,
        help="Directory for staged Markdown application packets (default: applications)",
    )

    parser = argparse.ArgumentParser(
        prog="tracker.py",
        description="Local SQLite tracker for JobsDB HK and Indeed HK (Gemini 4 Neon workflow).",
    )
    parser.add_argument("--db", default="jobs.db", help="Path to SQLite database (default: jobs.db)")
    parser.add_argument(
        "--apps-dir",
        default="applications",
        help="Directory for staged Markdown packets (default: applications)",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", parents=[common], help="Initialize jobs.db schema.")

    p_upsert = sub.add_parser("upsert", parents=[common], help="Insert or deduplicate one listing.")
    p_upsert.add_argument("--url", required=True, help="JobsDB HK or Indeed HK job URL")
    p_upsert.add_argument("--title", required=True, help="Job title")
    p_upsert.add_argument("--company", required=True, help="Company name")
    p_upsert.add_argument("--portal", choices=ALLOWED_PORTALS, help="Optional explicit portal")
    p_upsert.add_argument("--location", help="Job location in HK")
    p_upsert.add_argument("--salary", help="Salary text (e.g. HK$50,000 - HK$65,000/month)")
    p_upsert.add_argument("--description", help="Job description text")
    p_upsert.add_argument("--description-file", help="Path to text file with job description")
    p_upsert.add_argument("--apply-type", choices=ALLOWED_APPLY_TYPES, default="unknown")
    p_upsert.add_argument("--external-ats-url", help="External ATS URL if redirected off-site")
    p_upsert.add_argument("--actor", default="cli")

    p_json = sub.add_parser("import-json", parents=[common], help="Import listings from JSON.")
    p_json.add_argument("file", help="Path to JSON file")

    p_csv = sub.add_parser("import-csv", parents=[common], help="Import listings from CSV.")
    p_csv.add_argument("file", help="Path to CSV file")

    p_urls = sub.add_parser("import-urls", parents=[common], help="Import line-separated URLs.")
    p_urls.add_argument("file", help="Path to text file containing job URLs")

    p_email = sub.add_parser(
        "import-email", parents=[common], help="Import listings from saved .eml/.html job alert."
    )
    p_email.add_argument("file", help="Path to .eml or .html alert file")

    p_list = sub.add_parser("list", parents=[common], help="List tracked jobs.")
    p_list.add_argument("--status", choices=ALLOWED_STATUSES)
    p_list.add_argument("--portal", choices=ALLOWED_PORTALS)
    p_list.add_argument("--apply-type", choices=ALLOWED_APPLY_TYPES)
    p_list.add_argument("--min-score", type=int)
    p_list.add_argument("--search")
    p_list.add_argument("--limit", type=int, default=100)
    p_list.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    p_show = sub.add_parser("show", parents=[common], help="Show full details and audit events.")
    p_show.add_argument("job_id", type=int)
    p_show.add_argument("--json", action="store_true", dest="as_json")

    p_stage = sub.add_parser(
        "stage", parents=[common], help="Score a job (1-10), write packet, and mark staged/skipped."
    )
    p_stage.add_argument("job_id", type=int)
    p_stage.add_argument("--score", type=int, help="Fit score from 1 to 10")
    p_stage.add_argument("--rationale", help="Fit rationale")
    p_stage.add_argument("--matched-skills", help="Comma-separated matched skills")
    p_stage.add_argument("--missing-skills", help="Comma-separated missing skills")
    p_stage.add_argument("--summary", help="Tailored professional summary")
    p_stage.add_argument("--cover-letter", help="Cover letter body")
    p_stage.add_argument("--cover-letter-file", help="Path to cover letter text file")
    p_stage.add_argument("--answers-json", help="JSON string mapping screening question -> answer")
    p_stage.add_argument("--answers-file", help="Path to JSON file with screening answers")
    p_stage.add_argument("--resume-version", help="Resume version identifier from master_profile.md")
    p_stage.add_argument("--status", choices=ALLOWED_STATUSES, default="staged")
    p_stage.add_argument("--actor", default="neon")
    p_stage.add_argument("--force", action="store_true", help="Allow overwriting applied jobs")

    p_mark = sub.add_parser("mark", parents=[common], help="Transition job status with audit log.")
    p_mark.add_argument("job_id", type=int)
    p_mark.add_argument("--status", required=True, choices=ALLOWED_STATUSES)
    p_mark.add_argument("--reason", help="Optional note or failure reason")
    p_mark.add_argument("--actor", default="user")

    p_stats = sub.add_parser("stats", parents=[common], help="Show summary counts.")
    p_stats.add_argument("--json", action="store_true", dest="as_json")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    db_path = args.db
    apps_dir = args.apps_dir

    if args.command == "init":
        init_db(db_path)
        print(f"Initialized SQLite tracker at {db_path}")
        return 0

    init_db(db_path)

    with connect_db(db_path) as conn:
        if args.command == "upsert":
            desc = args.description
            if args.description_file:
                desc = Path(args.description_file).read_text(encoding="utf-8")
            result = upsert_job(
                conn,
                portal=args.portal,
                job_url=args.url,
                title=args.title,
                company=args.company,
                location=args.location,
                salary=args.salary,
                job_description=desc,
                apply_type=args.apply_type,
                external_ats_url=args.external_ats_url,
                actor=args.actor,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        if args.command == "import-json":
            print(json.dumps(import_json_file(conn, args.file), ensure_ascii=False, indent=2))
            return 0
        if args.command == "import-csv":
            print(json.dumps(import_csv_file(conn, args.file), ensure_ascii=False, indent=2))
            return 0
        if args.command == "import-urls":
            print(json.dumps(import_urls_file(conn, args.file), ensure_ascii=False, indent=2))
            return 0
        if args.command == "import-email":
            print(json.dumps(import_email_file(conn, args.file), ensure_ascii=False, indent=2))
            return 0

        if args.command == "list":
            rows = list_jobs(
                conn,
                status=args.status,
                portal=args.portal,
                apply_type=args.apply_type,
                min_score=args.min_score,
                search=args.search,
                limit=args.limit,
            )
            if args.as_json:
                print(json.dumps(rows, ensure_ascii=False, indent=2))
                return 0
            if not rows:
                print("No jobs matched filters.")
                return 0
            print(f"{'ID':<4} {'STATUS':<9} {'SCORE':<5} {'PORTAL':<10} {'ATS':<17} {'COMPANY':<24} TITLE")
            print("-" * 96)
            for row in rows:
                score_str = f"{row['fit_score']}/10" if row["fit_score"] is not None else "-"
                print(
                    f"{row['id']:<4} {row['status']:<9} {score_str:<5} "
                    f"{row['portal']:<10} {row['apply_type']:<17} "
                    f"{row['company'][:23]:<24} {row['title']}"
                )
            return 0

        if args.command == "show":
            job = get_job_with_events(conn, args.job_id)
            if job is None:
                print(f"Job #{args.job_id} not found.", file=sys.stderr)
                return 1
            if args.as_json:
                print(json.dumps(job, ensure_ascii=False, indent=2))
                return 0
            print(f"[{job['id']}] {job['title']} — {job['company']}")
            print(f"Portal: {job['portal']} | Status: {job['status']} | Score: {job['fit_score'] or '-'}")
            print(f"URL: {job['job_url']}")
            if job.get("salary"):
                print(f"Salary: {job['salary']} (min={job['salary_min_hkd']}, max={job['salary_max_hkd']})")
            if job.get("apply_type"):
                print(f"Apply Type: {job['apply_type']} ({job.get('ats_provider') or '-'})")
            if job.get("application_path"):
                print(f"Packet: {job['application_path']}")
            if job.get("fit_rationale"):
                print(f"Rationale: {job['fit_rationale']}")
            if job.get("error_reason"):
                print(f"Error Reason: {job['error_reason']}")
            print("\nEvents:")
            for ev in job["events"]:
                print(
                    f"  - {ev['created_at']} | {ev['event_type']} "
                    f"({ev['from_status']} -> {ev['to_status']}) by {ev['actor']}"
                    + (f" [{ev['notes']}]" if ev.get("notes") else "")
                )
            return 0

        if args.command == "stage":
            cover_letter = args.cover_letter
            if args.cover_letter_file:
                cover_letter = Path(args.cover_letter_file).read_text(encoding="utf-8")

            answers: dict[str, str] | None = None
            if args.answers_file:
                answers = json.loads(Path(args.answers_file).read_text(encoding="utf-8"))
            elif args.answers_json:
                answers = json.loads(args.answers_json)

            updated = stage_job(
                conn,
                job_id=args.job_id,
                applications_dir=apps_dir,
                score=args.score,
                rationale=args.rationale,
                matched_skills=_parse_comma_list(args.matched_skills),
                missing_skills=_parse_comma_list(args.missing_skills),
                summary=args.summary,
                cover_letter=cover_letter,
                screening_answers=answers,
                resume_version=args.resume_version,
                status=args.status,
                actor=args.actor,
                force=args.force,
            )
            print(
                json.dumps(
                    {
                        "id": updated["id"],
                        "status": updated["status"],
                        "fit_score": updated["fit_score"],
                        "application_path": updated["application_path"],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        if args.command == "mark":
            updated = mark_job_status(
                conn,
                job_id=args.job_id,
                to_status=args.status,
                actor=args.actor,
                error_reason=args.reason,
            )
            print(
                json.dumps(
                    {
                        "id": updated["id"],
                        "status": updated["status"],
                        "applied_at": updated["applied_at"],
                        "error_reason": updated["error_reason"],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0

        if args.command == "stats":
            stats = get_stats(conn)
            if args.as_json:
                print(json.dumps(stats, ensure_ascii=False, indent=2))
            else:
                print(f"Total jobs: {stats['total']} | Avg score: {stats['avg_fit_score'] or '-'}")
                print("By status:", json.dumps(stats["by_status"]))
                print("By portal:", json.dumps(stats["by_portal"]))
            return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
