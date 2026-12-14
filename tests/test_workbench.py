import html
import unittest
from datetime import datetime, timezone

from app.factory import create_app
from app.services import workbench


class WorkbenchServiceTests(unittest.TestCase):
    def test_kelly_positive_and_negative_edge(self):
        positive = workbench.run_kelly(probability=60, reward=50, risk=25, bankroll=10000)
        self.assertTrue(positive["ok"])
        self.assertEqual(positive["full_kelly_pct"], 40.0)
        self.assertEqual(positive["half_kelly_pct"], 20.0)
        self.assertEqual(positive["quarter_kelly_pct"], 10.0)
        self.assertEqual(positive["stakes"]["full"], 4000.0)
        self.assertEqual(positive["verdict"], "positive_edge")

        negative = workbench.run_kelly(probability=30, reward=50, risk=50, bankroll=10000)
        self.assertTrue(negative["ok"])
        self.assertLess(negative["full_kelly_pct"], 0)
        self.assertEqual(negative["clamped_full_pct"], 0.0)
        self.assertEqual(negative["stakes"]["full"], 0.0)
        self.assertEqual(negative["verdict"], "no_edge")

        invalid = workbench.run_kelly(probability=150, reward=-1, risk=10)
        self.assertFalse(invalid["ok"])
        self.assertIn("probability", invalid["errors"])
        self.assertIn("reward", invalid["errors"])

    def test_cidr_planner_ipv4_ipv6_and_containment(self):
        v4 = workbench.run_cidr_planner("10.42.0.0/22", split_prefix="24", check_ip="10.42.2.15")
        self.assertTrue(v4["ok"])
        self.assertEqual(v4["version"], 4)
        self.assertEqual(v4["usable_hosts"], 1022)
        self.assertEqual(v4["total_subnets"], 4)
        self.assertEqual(len(v4["subnets"]), 4)
        self.assertTrue(v4["check_result"]["contained"])

        outside = workbench.run_cidr_planner("10.42.0.0/22", check_ip="10.99.0.1")
        self.assertTrue(outside["ok"])
        self.assertFalse(outside["check_result"]["contained"])

        v6 = workbench.run_cidr_planner("2001:db8:42::/48", split_prefix="56")
        self.assertTrue(v6["ok"])
        self.assertEqual(v6["version"], 6)
        self.assertEqual(v6["total_subnets"], 256)
        self.assertEqual(len(v6["subnets"]), workbench.MAX_SUBNET_PREVIEW)
        self.assertTrue(v6["subnets_truncated"])

        bad = workbench.run_cidr_planner("not-a-cidr")
        self.assertFalse(bad["ok"])
        self.assertIn("cidr", bad["errors"])

    def test_cron_inspector_schedules_and_systemd(self):
        fixed_now = datetime(2026, 1, 5, 8, 50, tzinfo=timezone.utc)  # Monday
        res = workbench.run_cron_inspector("*/15 9-17 * * 1-5", count=4, now=fixed_now)
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["next_runs"]), 4)
        self.assertEqual(res["next_runs"][0]["iso"], "2026-01-05 09:00 UTC")
        self.assertEqual(res["next_runs"][1]["iso"], "2026-01-05 09:15 UTC")
        self.assertEqual(res["systemd_oncalendar"], "Mon..Fri *-*-* 9..17:0/15:00 UTC")
        self.assertIn("OnCalendar=Mon..Fri *-*-* 9..17:0/15:00 UTC", res["systemd_unit"])

        # Vixie cron: stepped DOM starting with * is ANDed with DOW, not ORed
        stepped = workbench.run_cron_inspector("0 0 */2 * 1", count=2, now=fixed_now)
        self.assertTrue(stepped["ok"])
        self.assertEqual(stepped["next_runs"][0]["weekday"], "Mon")
        self.assertEqual(stepped["next_runs"][0]["iso"], "2026-01-19 00:00 UTC")
        self.assertEqual(stepped["systemd_oncalendar"], "Mon *-*-1/2 0:0:00 UTC")

        # Both DOM and DOW restricted -> two OnCalendar rules (OR semantics) + named months
        both = workbench.run_cron_inspector("0 6 15 JAN-MAR 1", count=2, now=fixed_now)
        self.assertTrue(both["ok"])
        self.assertEqual(
            both["systemd_oncalendar_rules"],
            ["*-1..3-15 6:0:00 UTC", "Mon *-1..3-* 6:0:00 UTC"],
        )

        # 0-7 weekday covers all 7 days -> no weekday restriction in systemd
        all_days = workbench.run_cron_inspector("0 0 * * 0-7", count=1, now=fixed_now)
        self.assertTrue(all_days["ok"])
        self.assertEqual(all_days["systemd_oncalendar"], "*-*-* 0:0:00 UTC")

        macro = workbench.run_cron_inspector("@daily", count=2, now=fixed_now)
        self.assertTrue(macro["ok"])
        self.assertEqual(macro["normalized"], "0 0 * * *")
        self.assertEqual(macro["next_runs"][0]["iso"], "2026-01-06 00:00 UTC")

        impossible = workbench.run_cron_inspector("0 0 31 2 *", count=2, now=fixed_now)
        self.assertFalse(impossible["ok"])

        bad = workbench.run_cron_inspector("* * *")
        self.assertFalse(bad["ok"])

    def test_jd_matcher_stateless_proposals_and_gaps(self):
        report = workbench.run_jd_matcher(
            "We need Kubernetes with Helm, Go services, and Terraform.",
            "Ran Kubernetes clusters with Helm charts.\nBuilt Go services for inventory.",
        )
        self.assertTrue(report["ok"])
        matched_concepts = {item["concept"] for item in report["proposals"]}
        gap_concepts = {item["concept"] for item in report["gaps"]}
        self.assertIn("kubernetes", matched_concepts)
        self.assertIn("go", matched_concepts)
        self.assertIn("terraform", gap_concepts)
        self.assertGreater(report["coverage_pct"], 0)

        empty = workbench.run_jd_matcher("", "")
        self.assertFalse(empty["ok"])
        self.assertIn("jd", empty["errors"])
        self.assertIn("resume_text", empty["errors"])

        oversized = workbench.run_jd_matcher(
            "kubernetes " * 2000,
            "\n".join(f"line {i}" for i in range(workbench.MAX_RESUME_LINES + 5)),
        )
        self.assertFalse(oversized["ok"])
        self.assertIn("jd", oversized["errors"])

        too_many_lines = workbench.run_jd_matcher(
            "Need Go",
            "\n".join(f"line {i}" for i in range(workbench.MAX_RESUME_LINES + 5)),
        )
        self.assertFalse(too_many_lines["ok"])
        self.assertIn("resume_text", too_many_lines["errors"])

    def test_token_codec_jwt_hash_and_encodings(self):
        fixed_now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        jwt_res = workbench.run_token_codec("jwt", workbench.SAMPLE_JWT, now=fixed_now)
        self.assertTrue(jwt_res["ok"])
        self.assertEqual(jwt_res["alg"], "HS256")
        self.assertFalse(jwt_res["exp"]["is_past"])
        self.assertIn("Shaoyan Ji", jwt_res["claims_json"])

        hash_res = workbench.run_token_codec("hash", "hello", hmac_key="secret")
        self.assertTrue(hash_res["ok"])
        self.assertIn("SHA-256", hash_res["digests"])
        self.assertIn("HMAC-SHA256", hash_res["digests"])

        b64_enc = workbench.run_token_codec("base64_encode", "hello world")
        self.assertEqual(b64_enc["output"], "aGVsbG8gd29ybGQ=")
        b64_dec = workbench.run_token_codec("base64_decode", "aGVsbG8gd29ybGQ=")
        self.assertEqual(b64_dec["output"], "hello world")

        bad_jwt = workbench.run_token_codec("jwt", "not-a-jwt")
        self.assertFalse(bad_jwt["ok"])

        # Non-object JWT JSON (e.g. array / null) returns an input error, not 500
        non_obj_jwt = "W10.bnVsbA.sig"  # [] . null . sig
        non_obj_res = workbench.run_token_codec("jwt", non_obj_jwt)
        self.assertFalse(non_obj_res["ok"])
        self.assertIn("JSON objects", non_obj_res["errors"]["payload"])

        # Out-of-range timestamp (epoch milliseconds) is reported cleanly without crashing
        import base64 as _b64, json as _json
        h = _b64.urlsafe_b64encode(_json.dumps({"alg": "HS256"}).encode()).decode().rstrip("=")
        p = _b64.urlsafe_b64encode(_json.dumps({"exp": 1700000000000000}).encode()).decode().rstrip("=")
        ms_res = workbench.run_token_codec("jwt", f"{h}.{p}.sig", now=fixed_now)
        self.assertTrue(ms_res["ok"])
        self.assertTrue(ms_res["exp"]["invalid"])


class WorkbenchRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "CSRF_TOKEN": "test-csrf"})
        self.client = self.app.test_client()

    def _json_headers(self):
        return {
            "Accept": "application/json",
            "X-Requested-With": "json-runtime",
        }

    def test_directory_and_filtering(self):
        res = self.client.get("/tools")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"CIDR &amp; Subnet Planner", res.data)

        filtered = self.client.get("/tools?category=Networking")
        self.assertEqual(filtered.status_code, 200)
        self.assertIn(b"CIDR &amp; Subnet Planner", filtered.data)
        self.assertNotIn(b"Kelly Criterion &amp; EV Sizer", filtered.data)

        searched = self.client.get("/tools?q=systemd", headers=self._json_headers())
        self.assertEqual(searched.status_code, 200)
        self.assertIn("Cron &amp; Systemd Timer Inspector", searched.json["#content"]["innerHTML"])

    def test_all_tool_pages_and_run_endpoints(self):
        for tool in workbench.TOOLS:
            slug = tool["slug"]
            page = self.client.get(f"/tools/{slug}")
            self.assertEqual(page.status_code, 200, slug)
            self.assertIn(html.escape(tool["name"]).encode(), page.data)

            patch_res = self.client.get(f"/tools/{slug}", headers=self._json_headers())
            self.assertEqual(patch_res.status_code, 200, slug)
            self.assertIn("#content", patch_res.json)

        kelly_run = self.client.get(
            "/tools/kelly-criterion/run?probability=60&reward=50&risk=25&bankroll=5000"
        )
        self.assertEqual(kelly_run.status_code, 200)
        self.assertIn("40.0%", kelly_run.json["#tool-result"]["innerHTML"])

        jd_page = self.client.get("/tools/jd-matcher")
        self.assertNotIn(b"test-csrf", jd_page.data)
        codec_page = self.client.get("/tools/token-codec")
        self.assertNotIn(b"test-csrf", codec_page.data)

        jd_run = self.client.post(
            "/tools/jd-matcher/run",
            data={
                "jd": "Need Go and Kubernetes",
                "resume_text": "Built Go services on Kubernetes",
            },
        )
        self.assertEqual(jd_run.status_code, 200)
        self.assertIn("100.0%", jd_run.json["#tool-result"]["innerHTML"])

        missing = self.client.get("/tools/does-not-exist")
        self.assertEqual(missing.status_code, 404)


if __name__ == "__main__":
    unittest.main()
