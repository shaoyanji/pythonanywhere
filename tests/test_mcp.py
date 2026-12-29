import base64
import json
import unittest
from unittest.mock import patch

from app.services.resume import pdf
from tests.test_cover_letter import LETTER, fake_run
from tests.test_resume import SAMPLE_JD, ResumeTestCase, pdfcpu_available

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


class McpTestCase(ResumeTestCase):
    def setUp(self):
        super().setUp()
        self.app.config["MCP_TOKEN"] = TOKEN

    def rpc(self, method, params=None, headers=AUTH, request_id=1):
        body = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            body["params"] = params
        return self.client.post("/mcp", json=body, headers=headers)

    def call(self, name, arguments=None):
        response = self.rpc("tools/call", {"name": name, "arguments": arguments or {}})
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def mocked_pdfcpu(self):
        return patch.object(pdf, "_run", side_effect=fake_run), patch.object(
            pdf, "pdfcpu_binary", return_value="/bin/pdfcpu"
        )


class McpProtocolTests(McpTestCase):
    def test_disabled_without_token(self):
        self.app.config["MCP_TOKEN"] = None
        self.assertEqual(self.rpc("ping").status_code, 404)
        self.assertEqual(self.client.get("/mcp").status_code, 404)

    def test_auth(self):
        self.assertEqual(self.rpc("ping", headers={}).status_code, 401)
        wrong = self.rpc("ping", headers={"Authorization": "Bearer nope"})
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(wrong.headers["WWW-Authenticate"], "Bearer")
        self.assertEqual(self.rpc("ping", headers={"X-Fleet-Token": "nope"}).status_code, 401)
        self.assertEqual(self.rpc("ping", headers={"X-Fleet-Token": TOKEN}).status_code, 200)
        self.assertEqual(self.client.post("/mcp?token=" + TOKEN, json={}).status_code, 401)

    def test_uses_constant_time_compare(self):
        with patch("app.blueprints.mcp.hmac.compare_digest", return_value=True) as compare:
            self.assertEqual(self.rpc("ping", headers={"Authorization": "Bearer x"}).status_code, 200)
        compare.assert_called_once()

    def test_csrf_exempt_but_other_posts_still_protected(self):
        self.assertEqual(self.rpc("ping").status_code, 200)
        self.assertEqual(self.client.post("/api/anything", data={}).status_code, 403)

    def test_non_post_is_405(self):
        for method in ("get", "delete", "put"):
            response = getattr(self.client, method)("/mcp", headers=AUTH)
            self.assertEqual(response.status_code, 405)
            self.assertEqual(response.headers["Allow"], "POST")

    def test_initialize(self):
        result = self.rpc("initialize", {"protocolVersion": "2025-03-26"}).get_json()["result"]
        self.assertEqual(result["protocolVersion"], "2025-03-26")
        self.assertEqual(result["capabilities"], {"tools": {"listChanged": False}})
        self.assertEqual(result["serverInfo"]["name"], "pythonanywhere-resume-mcp")
        fallback = self.rpc("initialize", {"protocolVersion": "1999-01-01"}).get_json()["result"]
        self.assertEqual(fallback["protocolVersion"], "2024-11-05")

    def test_ping_and_notification(self):
        self.assertEqual(self.rpc("ping").get_json(), {"jsonrpc": "2.0", "id": 1, "result": {}})
        response = self.client.post(
            "/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=AUTH
        )
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data, b"")

    def test_tools_list(self):
        tools = self.rpc("tools/list").get_json()["result"]["tools"]
        self.assertEqual(
            [t["name"] for t in tools],
            ["list_variants", "get_variant", "analyze_job", "build_resume_pdf", "build_cover_letter_pdf"],
        )
        for tool in tools:
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertIn("annotations", tool)

    def test_errors(self):
        bad_json = self.client.post("/mcp", data="{nope", headers={**AUTH, "Content-Type": "application/json"})
        self.assertEqual(bad_json.get_json()["error"]["code"], -32700)
        batch = self.client.post("/mcp", json=[{"jsonrpc": "2.0", "id": 1, "method": "ping"}], headers=AUTH)
        self.assertEqual(batch.get_json()["error"]["code"], -32600)
        self.assertEqual(self.rpc("nope").get_json()["error"]["code"], -32601)
        self.assertEqual(self.rpc("tools/call", {"name": "nope"}).get_json()["error"]["code"], -32602)
        self.assertEqual(
            self.rpc("tools/call", {"name": "analyze_job", "arguments": {}}).get_json()["error"]["code"], -32602
        )

    def test_oversize_body(self):
        response = self.client.post("/mcp", data=b"x" * (256 * 1024 + 1), headers=AUTH)
        self.assertEqual(response.status_code, 413)


class McpToolTests(McpTestCase):
    def test_list_and_get_variant(self):
        (self.variants / "acme").mkdir()
        listing = self.call("list_variants")["result"]
        self.assertEqual(json.loads(listing["content"][0]["text"])[0]["name"], "acme")
        base = self.call("get_variant", {"name": "base"})["result"]
        self.assertIn("sections", json.loads(base["content"][0]["text"]))
        fallback = self.call("get_variant", {"name": "acme"})["result"]
        self.assertFalse(fallback["isError"])
        for name in ("missing", "../etc"):
            self.assertTrue(self.call("get_variant", {"name": name})["result"]["isError"])

    def test_analyze_job_does_not_save(self):
        (self.variants / "acme").mkdir()
        result = self.call("analyze_job", {"jd_text": SAMPLE_JD, "variant": "acme"})["result"]
        self.assertFalse(result["isError"])
        self.assertIn("skills/Go", result["content"][0]["text"])
        self.assertFalse((self.variants / "acme" / "proposals.json").exists())

    def test_build_resume_pdf(self):
        (self.variants / "acme").mkdir()
        run, binary = self.mocked_pdfcpu()
        with run, binary:
            result = self.call("build_resume_pdf", {"variant": "acme"})["result"]
        self.assertFalse(result["isError"])
        summary = json.loads(result["content"][0]["text"])
        self.assertEqual(summary["filename"], "resume-acme.pdf")
        resource = result["content"][1]["resource"]
        self.assertEqual(resource["mimeType"], "application/pdf")
        self.assertEqual(base64.b64decode(resource["blob"]), b"%PDF-1.7 stub")
        self.assertFalse((self.variants / "acme" / "resume.json").exists())
        self.assertFalse((self.variants / "acme" / "approved.json").exists())
        self.assertTrue(self.call("build_resume_pdf", {"variant": "missing"})["result"]["isError"])

    def test_build_cover_letter_pdf(self):
        run, binary = self.mocked_pdfcpu()
        with run, binary:
            result = self.call("build_cover_letter_pdf", LETTER)["result"]
        self.assertFalse(result["isError"])
        resource = result["content"][1]["resource"]
        self.assertEqual(resource["uri"], "resume-pdf://cover-letter-acme-corp.pdf")
        self.assertEqual(resource["mimeType"], "application/pdf")
        self.assertEqual(base64.b64decode(resource["blob"]), b"%PDF-1.7 stub")

    def test_invalid_cover_letter_is_tool_error(self):
        result = self.call("build_cover_letter_pdf", {"company": "A"})["result"]
        self.assertTrue(result["isError"])

    def test_oversize_pdf_rejected(self):
        run, binary = self.mocked_pdfcpu()
        with run, binary, patch("app.services.resume.mcp_tools.MAX_PDF_BYTES", 4):
            result = self.call("build_cover_letter_pdf", LETTER)["result"]
        self.assertTrue(result["isError"])

    @unittest.skipUnless(pdfcpu_available(), "pdfcpu not installed")
    def test_real_cover_letter_render(self):
        result = self.call("build_cover_letter_pdf", LETTER)["result"]
        blob = result["content"][1]["resource"]["blob"]
        self.assertTrue(base64.b64decode(blob).startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
