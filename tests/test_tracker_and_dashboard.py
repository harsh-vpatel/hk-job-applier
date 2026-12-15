"""Unit and integration tests for scripts/tracker.py and scripts/dashboard.py."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dashboard  # noqa: E402
import tracker  # noqa: E402


class TestNormalizersAndParsing(unittest.TestCase):
    def test_canonicalize_jobsdb_hk_and_indeed_hk(self) -> None:
        canon_jdb, portal_jdb, ext_jdb = tracker.canonicalize_job_url(
            "https://hk.jobsdb.com/hk/en/job/senior-python-dev-88412011?type=standout#details"
        )
        self.assertEqual(canon_jdb, "https://hk.jobsdb.com/job/88412011")
        self.assertEqual(portal_jdb, "jobsdb_hk")
        self.assertEqual(ext_jdb, "88412011")

        canon_ind, portal_ind, ext_ind = tracker.canonicalize_job_url(
            "https://hk.indeed.com/rc/clk?jk=4a9f8821c0e7&from=serp&vjs=3"
        )
        self.assertEqual(canon_ind, "https://hk.indeed.com/viewjob?jk=4a9f8821c0e7")
        self.assertEqual(portal_ind, "indeed_hk")
        self.assertEqual(ext_ind, "4a9f8821c0e7")

        with self.assertRaises(ValueError):
            tracker.canonicalize_job_url("https://example.com/jobs/123")

    def test_dedup_fingerprint_normalizes_hk_suffixes(self) -> None:
        fp1 = tracker.compute_dedup_fingerprint(
            "jobsdb_hk", "Pacific PayTech (Hong Kong) Limited", "Senior Backend Engineer"
        )
        fp2 = tracker.compute_dedup_fingerprint(
            "jobsdb_hk", "Pacific PayTech Ltd.", "Senior Backend Engineer (HK)"
        )
        fp3 = tracker.compute_dedup_fingerprint(
            "indeed_hk", "Pacific PayTech Ltd.", "Senior Backend Engineer"
        )
        self.assertEqual(fp1, fp2)
        self.assertNotEqual(fp1, fp3)

    def test_parse_hkd_salary(self) -> None:
        self.assertEqual(tracker.parse_hkd_salary("HK$45,000 - HK$60,000/month"), (45000, 60000))
        self.assertEqual(tracker.parse_hkd_salary("45k - 60k"), (45000, 60000))
        self.assertEqual(tracker.parse_hkd_salary("HK$55K+ (with 13th month bonus)"), (55000, None))
        self.assertEqual(tracker.parse_hkd_salary("HK$720,000 per year"), (60000, None))
        self.assertEqual(tracker.parse_hkd_salary("HK$250 / hour"), (None, None))

    def test_classify_apply_type(self) -> None:
        self.assertEqual(
            tracker.classify_apply_type(
                "unknown", "https://acme.wd3.myworkdayjobs.com/en-US/Careers/job/123"
            ),
            ("external_ats", "workday"),
        )
        self.assertEqual(
            tracker.classify_apply_type(
                "portal_easy_apply", "https://boards.greenhouse.io/company/jobs/999"
            ),
            ("external_ats", "greenhouse"),
        )
        self.assertEqual(
            tracker.classify_apply_type(None, "https://jobs.lever.co/company/abc"),
            ("external_ats", "lever"),
        )
        self.assertEqual(
            tracker.classify_apply_type("portal_easy_apply", None),
            ("portal_easy_apply", None),
        )


class TestTrackerDatabaseAndImporters(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.db_path = self.root / "jobs.db"
        self.apps_dir = self.root / "applications"
        tracker.init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_multilayer_dedup_and_sparse_stub_enrichment(self) -> None:
        with tracker.connect_db(self.db_path) as conn:
            # 1. Sparse URL stub first
            r1 = tracker.upsert_job(
                conn,
                job_url="https://hk.jobsdb.com/job/1001001?ref=alert",
                title="Untitled Role",
                company="Unknown Company",
                actor="import_urls",
            )
            self.assertTrue(r1["created"])
            job_id = r1["job"]["id"]

            # 2. Same job via slug URL + full metadata -> enriched, not duplicated
            r2 = tracker.upsert_job(
                conn,
                job_url="https://hk.jobsdb.com/job/backend-eng-1001001?type=standout",
                title="Backend Engineer",
                company="HarbourFin Technologies Limited",
                location="Central, Hong Kong",
                salary="HK$55,000 - HK$65,000/month",
                job_description="FastAPI + PostgreSQL role.",
                apply_type="portal_easy_apply",
                actor="browser",
            )
            self.assertFalse(r2["created"])
            self.assertTrue(r2["enriched"])
            self.assertEqual(r2["dedup_reason"], "job_url")
            self.assertEqual(r2["job"]["id"], job_id)
            self.assertEqual(r2["job"]["title"], "Backend Engineer")
            self.assertEqual(r2["job"]["salary_min_hkd"], 55000)

            # 3. Repost with different ID & HK suffix -> blocked by fingerprint
            r3 = tracker.upsert_job(
                conn,
                job_url="https://hk.jobsdb.com/job/9999999",
                title="Backend Engineer",
                company="HarbourFin Technologies (HK) Ltd.",
            )
            self.assertFalse(r3["created"])
            self.assertEqual(r3["dedup_reason"], "company_title_fingerprint")

            # 4. Indeed jk duplicate across /rc/clk and /viewjob
            i1 = tracker.upsert_job(
                conn,
                job_url="https://hk.indeed.com/rc/clk?jk=abc987",
                title="Platform Engineer",
                company="Kowloon Cloud",
            )
            self.assertTrue(i1["created"])
            i2 = tracker.upsert_job(
                conn,
                job_url="https://hk.indeed.com/viewjob?jk=abc987&from=web",
                title="Platform Engineer",
                company="Kowloon Cloud",
            )
            self.assertFalse(i2["created"])
            self.assertEqual(i2["dedup_reason"], "job_url")

    def test_importers_json_csv_urls_email(self) -> None:
        csv_file = self.root / "jobs.csv"
        csv_file.write_text(
            "url,job_title,employer,salary,location\n"
            "https://hk.indeed.com/viewjob?jk=csv001,Data Engineer,Peak Analytics,HK$50k-62k,Wan Chai\n",
            encoding="utf-8",
        )
        urls_file = self.root / "urls.txt"
        urls_file.write_text(
            "# Sample URLs\nhttps://hk.jobsdb.com/job/77771111\n",
            encoding="utf-8",
        )

        with tracker.connect_db(self.db_path) as conn:
            res_json = tracker.import_json_file(conn, ROOT_DIR / "examples" / "sample_jobs.json")
            self.assertEqual(res_json["inserted"], 3)
            self.assertEqual(res_json["duplicates_skipped"], 1)
            self.assertEqual(res_json["errors"], [])

            res_csv = tracker.import_csv_file(conn, csv_file)
            self.assertEqual(res_csv["inserted"], 1)

            res_urls = tracker.import_urls_file(conn, urls_file)
            self.assertEqual(res_urls["inserted"], 1)

            res_eml = tracker.import_email_file(conn, ROOT_DIR / "examples" / "sample_alert.eml")
            # 88412011 already came from sample_jobs.json; 77c0de9911aa and 88450002 are new
            self.assertEqual(res_eml["inserted"], 2)
            self.assertEqual(res_eml["duplicates_skipped"], 1)

    def test_stage_mark_and_protect_applied_jobs(self) -> None:
        with tracker.connect_db(self.db_path) as conn:
            res = tracker.upsert_job(
                conn,
                job_url="https://hk.jobsdb.com/job/5551234",
                title="Senior Python Engineer",
                company="Victoria Tech Limited",
                location="Central",
                salary="HK$60,000/month",
                apply_type="portal_easy_apply",
            )
            job_id = res["job"]["id"]

            staged = tracker.stage_job(
                conn,
                job_id=job_id,
                applications_dir=self.apps_dir,
                score=9,
                rationale="Strong FastAPI + Postgres match in HK FinTech.",
                matched_skills=["Python", "FastAPI", "PostgreSQL"],
                missing_skills=["Go"],
                summary="6+ years building HK settlement APIs.",
                cover_letter="Dear Hiring Manager,\nI am excited to apply...",
                screening_answers={
                    "Expected Monthly Salary": "HK$62,000",
                    "Work Authorization": "HK Permanent Resident",
                },
                resume_version="cv-hk-2026-v1",
                status="staged",
            )
            self.assertEqual(staged["status"], "staged")
            self.assertEqual(staged["fit_score"], 9)
            packet_path = Path(staged["application_path"])
            self.assertTrue(packet_path.exists())
            packet_text = packet_path.read_text(encoding="utf-8")
            self.assertIn("9/10", packet_text)
            self.assertIn("cv-hk-2026-v1", packet_text)
            self.assertIn("HK$62,000", packet_text)

            applied = tracker.mark_job_status(
                conn, job_id=job_id, to_status="applied", actor="user"
            )
            self.assertEqual(applied["status"], "applied")
            self.assertIsNotNone(applied["applied_at"])

            # Protected against accidental overwrite
            with self.assertRaises(ValueError):
                tracker.stage_job(
                    conn,
                    job_id=job_id,
                    applications_dir=self.apps_dir,
                    score=7,
                    status="staged",
                )

            # Failure reason logging on a second job
            j2 = tracker.upsert_job(
                conn,
                job_url="https://hk.indeed.com/viewjob?jk=fail999",
                title="Cloud Engineer",
                company="Harbour Cloud",
            )["job"]["id"]
            failed = tracker.mark_job_status(
                conn,
                job_id=j2,
                to_status="failed",
                actor="user",
                error_reason="Employer ATS form closed",
            )
            self.assertEqual(failed["status"], "failed")
            self.assertEqual(failed["error_reason"], "Employer ATS form closed")
            event_types = [e["event_type"] for e in failed["events"]]
            self.assertIn("status_failed", event_types)


class TestLocalDashboardHTTP(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.db_path = self.root / "jobs.db"
        self.apps_dir = self.root / "applications"
        tracker.init_db(self.db_path)

        with tracker.connect_db(self.db_path) as conn:
            created = tracker.upsert_job(
                conn,
                job_url="https://hk.indeed.com/viewjob?jk=dash001",
                title="Platform Engineer <script>alert(1)</script>",
                company="Lion Rock FinTech Ltd",
                location="Central, HK",
                salary="HK$60,000 - HK$70,000/month",
                external_ats_url="https://lionrock.wd1.myworkdayjobs.com/en-US/HK/job/1",
            )
            self.job_id = created["job"]["id"]
            tracker.stage_job(
                conn,
                job_id=self.job_id,
                applications_dir=self.apps_dir,
                score=8,
                rationale="Good cloud & Python overlap.",
                matched_skills=["Python", "Kubernetes"],
                missing_skills=["Terraform"],
                cover_letter="Initial cover letter text.",
                resume_version="cv-hk-2026-v1",
            )

        self.server = dashboard.create_server(
            host="127.0.0.1",
            port=0,
            db_path=self.db_path,
            apps_dir=self.apps_dir,
        )
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.tmpdir.cleanup()

    def _url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def test_dashboard_routes_packet_edit_and_status_update(self) -> None:
        # 1. GET / renders and escapes XSS payloads
        with urllib.request.urlopen(self._url("/")) as resp:
            self.assertEqual(resp.status, 200)
            html_body = resp.read().decode("utf-8")
            self.assertIn("Lion Rock FinTech Ltd", html_body)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_body)
            self.assertNotIn("<script>alert(1)</script>", html_body)

        # 2. GET /api/stats & /api/jobs
        with urllib.request.urlopen(self._url("/api/stats")) as resp:
            stats = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(stats["total"], 1)
            self.assertEqual(stats["by_status"]["staged"], 1)

        with urllib.request.urlopen(self._url("/api/jobs?status=staged")) as resp:
            jobs = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(len(jobs), 1)
            self.assertEqual(jobs[0]["ats_provider"], "workday")

        # 3. GET /jobs/<id>
        with urllib.request.urlopen(self._url(f"/jobs/{self.job_id}")) as resp:
            detail_html = resp.read().decode("utf-8")
            self.assertIn("External ATS Redirect Detected", detail_html)
            self.assertIn("Initial cover letter text.", detail_html)

        # 4. POST /jobs/<id>/packet saves updated packet
        form_packet = urllib.parse.urlencode(
            {"packet_text": "# Edited Packet\nUpdated HK cover letter."}
        ).encode("utf-8")
        req_packet = urllib.request.Request(
            self._url(f"/jobs/{self.job_id}/packet"),
            data=form_packet,
            method="POST",
        )
        with urllib.request.urlopen(req_packet) as resp:
            updated_detail = resp.read().decode("utf-8")
            self.assertIn("Updated HK cover letter.", updated_detail)
            self.assertIn("Packet saved.", updated_detail)

        # 5. POST /jobs/<id>/status confirms applied and logs audit event
        form_status = urllib.parse.urlencode({"status": "applied"}).encode("utf-8")
        req_status = urllib.request.Request(
            self._url(f"/jobs/{self.job_id}/status"),
            data=form_status,
            method="POST",
        )
        with urllib.request.urlopen(req_status) as resp:
            after_apply = resp.read().decode("utf-8")
            self.assertIn("Status: applied", after_apply)
            self.assertIn("status_applied", after_apply)


if __name__ == "__main__":
    unittest.main()
