import json
import unittest
from unittest.mock import patch
from subprocess import CompletedProcess

from app.services.resume import pdf, store
from tests.test_resume import BASE_RESUME, ResumeTestCase, digest_of, pdfcpu_available, pdf_text_positions

LETTER = {
    "company": "Acme Corp",
    "recipient": "Jane Doe",
    "role": "Platform Engineer",
    "date": "2025-03-04",
    "address": ["1 Main St", "Berlin"],
    "body": ["I would like to apply.", "My experience fits."],
}


def fake_run(arguments, timeout=60):
    if arguments[1] in ("create", "optimize"):
        with open(arguments[3], "wb") as handle:
            handle.write(b"%PDF-1.7 stub")
    return CompletedProcess(arguments, 0, stdout="validation ok\n", stderr="")


class CoverLetterTests(ResumeTestCase):
    def texts(self, content):
        return [e["value"] for page in content["pages"].values() for e in page["content"]["text"]]

    def test_content_has_positions_int_sizes_and_text(self):
        resume = json.loads(BASE_RESUME.read_text())
        with self.app.app_context():
            content = pdf.build_cover_letter_content(pdf.normalize_cover_letter(LETTER), resume)
        elements = [e for page in content["pages"].values() for e in page["content"]["text"]]
        for element in elements:
            self.assertIn("pos", element)
            self.assertIsInstance(element["font"]["size"], int)
        joined = "\n".join(self.texts(content))
        for needle in ("Acme Corp", "Jane Doe", "Dear Jane Doe,", "I would like to apply.", "March 4, 2025", "Sincerely,"):
            self.assertIn(needle, joined)

    def test_long_body_paginates(self):
        resume = json.loads(BASE_RESUME.read_text())
        letter = pdf.normalize_cover_letter({"company": "Acme", "body": ["word " * 190] * 8})
        with self.app.app_context():
            content = pdf.build_cover_letter_content(letter, resume)
        self.assertGreater(len(content["pages"]), 1)

    def test_normalize_rejects_bad_input(self):
        bad = [
            {"body": ["x"]},
            {"company": "A"},
            {"company": "A", "body": []},
            {"company": "A", "body": [1]},
            {"company": 5, "body": "x"},
            {"company": "A" * 201, "body": "x"},
            {"company": "A", "body": "x" * 8001},
            {"company": "A", "body": "x", "address": ["l"] * 7},
            {"company": "A", "body": "x", "address": "street"},
            {"company": "A", "body": "x", "subject": ["s"]},
        ]
        for fields in bad:
            with self.subTest(fields=fields), self.assertRaises(pdf.PdfError):
                pdf.normalize_cover_letter(fields)

    def test_normalize_splits_string_body(self):
        result = pdf.normalize_cover_letter({"company": "A", "body": "one\n\ntwo\nstill two"})
        self.assertEqual(result["body"], ["one", "two still two"])
        self.assertEqual(result["sign_off"], "Sincerely,")

    def test_build_with_mocked_pdfcpu_is_stateless(self):
        before = digest_of(BASE_RESUME)
        with self.app.app_context(), patch.object(pdf, "_run", side_effect=fake_run), patch.object(
            pdf, "pdfcpu_binary", return_value="/bin/pdfcpu"
        ):
            result = pdf.build_cover_letter_pdf(LETTER)
        self.assertEqual(result["pdf"], b"%PDF-1.7 stub")
        self.assertEqual(result["filename"], "cover-letter-acme-corp.pdf")
        self.assertEqual(result["validate"], "ok")
        self.assertEqual(result["size_bytes"], len(b"%PDF-1.7 stub"))
        self.assertEqual(list(self.variants.iterdir()), [])
        self.assertEqual(digest_of(BASE_RESUME), before)

    def test_invalid_input_never_renders(self):
        with self.app.app_context(), patch.object(pdf, "_run") as run:
            with self.assertRaises(pdf.PdfError):
                pdf.build_cover_letter_pdf({"company": "A"})
        run.assert_not_called()

    @unittest.skipUnless(pdfcpu_available(), "pdfcpu not installed")
    def test_real_render_draws_lines_at_distinct_positions(self):
        with self.app.app_context():
            result = pdf.build_cover_letter_pdf(LETTER)
        self.assertTrue(result["pdf"].startswith(b"%PDF"))
        path = self.variants / "out.pdf"
        path.write_bytes(result["pdf"])
        ys = [y for _x, y, _t in pdf_text_positions(path)]
        self.assertGreater(len(ys), 8)
        self.assertEqual(len(ys), len(set(ys)))
