"""Tool registry for the MCP endpoint (app/blueprints/mcp.py).

All tools are non-destructive. ``build_resume_pdf`` only writes build artifacts
under ``variants/<name>/build/`` (as the admin UI does). Nothing here calls
``store.save_fields`` or ``store.apply_approved``, so the approval gate is
untouched: only a human-approved apply can change a variant's ``resume.json``.
``analyze_job`` does not save proposals.

PDF return decision: the PDF is returned inline as a base64 ``resource`` blob in
the ``tools/call`` result. There is no download URL: the server is stateless,
adds no extra auth surface, runs a single worker, and the PDFs are ~10-30 KB.
Results above ``MAX_PDF_BYTES`` are rejected with a tool error.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import subprocess

from app.services.resume import analysis, pdf, store

LOGGER = logging.getLogger(__name__)

MAX_PDF_BYTES = 1024 * 1024
MAX_JD_CHARS = 20000


class ToolError(Exception):
    """A failure reported to the client as ``isError`` rather than JSON-RPC."""


class InvalidParams(Exception):
    """Arguments do not match the tool schema (JSON-RPC -32602)."""


def _text(payload) -> list[dict]:
    return [{"type": "text", "text": payload if isinstance(payload, str) else json.dumps(payload, indent=2)}]


def _optional_name(arguments: dict, key: str = "variant") -> str | None:
    value = arguments.get(key)
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise InvalidParams(f"{key} must be a string")
    return value


def _existing_variant(name: str) -> str:
    if not store.variant_dir(name).is_dir():
        raise store.UnknownVariant(f"unknown variant: {name!r}")
    return name


def _pdf_content(filename: str, data: bytes, pages: int) -> list[dict]:
    if len(data) > MAX_PDF_BYTES:
        raise ToolError(f"PDF is {len(data)} bytes, above the {MAX_PDF_BYTES} byte limit")
    summary = {
        "filename": filename,
        "pages": pages,
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    return [
        {"type": "text", "text": json.dumps(summary)},
        {
            "type": "resource",
            "resource": {
                "uri": f"resume-pdf://{filename}",
                "mimeType": "application/pdf",
                "blob": base64.b64encode(data).decode("ascii"),
            },
        },
    ]


def list_variants(arguments: dict) -> list[dict]:
    return _text(store.list_variants())


def get_variant(arguments: dict) -> list[dict]:
    name = arguments.get("name")
    if not isinstance(name, str) or not name:
        raise InvalidParams("name is required")
    if name == "base":
        return _text(store.load_base())
    _existing_variant(name)
    return _text(store.load_variant(name) or store.load_base())


def analyze_job(arguments: dict) -> list[dict]:
    jd_text = arguments.get("jd_text")
    if not isinstance(jd_text, str) or not jd_text.strip():
        raise InvalidParams("jd_text is required")
    if len(jd_text) > MAX_JD_CHARS:
        raise InvalidParams(f"jd_text exceeds {MAX_JD_CHARS} characters")
    variant = _optional_name(arguments)
    resume = None
    if variant and variant != "base":
        resume = store.load_variant(_existing_variant(variant))
    return _text(analysis.analyze_job(jd_text, resume or store.load_base()))


def build_resume_pdf(arguments: dict) -> list[dict]:
    name = arguments.get("variant")
    if not isinstance(name, str) or not name:
        raise InvalidParams("variant is required")
    _existing_variant(name)
    status = pdf.build_pdf(name)
    data = store.pdf_path(name).read_bytes()
    return _pdf_content(f"resume-{name}.pdf", data, status["pages"])


COVER_LETTER_KEYS = ("company", "recipient", "role", "date", "subject", "salutation", "body", "sign_off", "address")


def build_cover_letter_pdf(arguments: dict) -> list[dict]:
    fields = {key: arguments[key] for key in COVER_LETTER_KEYS if key in arguments}
    result = pdf.build_cover_letter_pdf(fields, _optional_name(arguments))
    return _pdf_content(result["filename"], result["pdf"], result["pages"])


_READ_ONLY = {"readOnlyHint": True}
_STR = {"type": "string"}

TOOLS = {
    "list_variants": {
        "description": "List resume variants with build and approval status.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {**_READ_ONLY, "title": "List variants"},
        "handler": list_variants,
    },
    "get_variant": {
        "description": (
            "Return a resume as JSON. Use name 'base' for the base resume. A variant without "
            "its own resume.json returns the base resume."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"name": {**_STR, "description": "Variant slug or 'base'."}},
            "required": ["name"],
            "additionalProperties": False,
        },
        "annotations": {**_READ_ONLY, "title": "Get variant"},
        "handler": get_variant,
    },
    "analyze_job": {
        "description": (
            "Match a job description against a resume and return proposed mappings and gaps. "
            "Read-only: proposals are not saved and nothing is applied."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "jd_text": {**_STR, "maxLength": MAX_JD_CHARS},
                "variant": {**_STR, "description": "Variant slug; defaults to the base resume."},
            },
            "required": ["jd_text"],
            "additionalProperties": False,
        },
        "annotations": {**_READ_ONLY, "title": "Analyze job"},
        "handler": analyze_job,
    },
    "build_resume_pdf": {
        "description": (
            "Render a variant's resume to PDF and return it as a base64 resource. Reads the "
            "variant's resume.json (or the base) and writes only variants/<name>/build/ "
            "artifacts. It never edits resume.json: only a human-approved apply can."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"variant": {**_STR, "description": "Existing variant slug."}},
            "required": ["variant"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "title": "Build resume PDF"},
        "handler": build_resume_pdf,
    },
    "build_cover_letter_pdf": {
        "description": (
            "Render a cover letter to PDF (stateless, nothing is stored) and return it as a "
            "base64 resource. Contact details come from the chosen variant or the base resume."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "company": {**_STR, "maxLength": pdf.MAX_FIELD},
                "recipient": {**_STR, "maxLength": pdf.MAX_FIELD},
                "role": {**_STR, "maxLength": pdf.MAX_FIELD},
                "date": {**_STR, "description": "ISO date (YYYY-MM-DD) or free text."},
                "subject": {**_STR, "maxLength": pdf.MAX_FIELD},
                "salutation": {**_STR, "maxLength": pdf.MAX_FIELD},
                "body": {
                    "description": "Paragraphs as an array, or one string split on blank lines.",
                    "oneOf": [{"type": "string", "maxLength": pdf.MAX_BODY}, {"type": "array", "items": _STR}],
                },
                "sign_off": {**_STR, "maxLength": pdf.MAX_FIELD},
                "address": {"type": "array", "items": _STR, "maxItems": pdf.MAX_ADDRESS_LINES},
                "variant": {**_STR, "description": "Variant slug for contact details; defaults to base."},
            },
            "required": ["company", "body"],
            "additionalProperties": False,
        },
        "annotations": {**_READ_ONLY, "title": "Build cover letter PDF"},
        "handler": build_cover_letter_pdf,
    },
}


def list_tools() -> list[dict]:
    return [
        {"name": name, "description": spec["description"], "inputSchema": spec["inputSchema"], "annotations": spec["annotations"]}
        for name, spec in TOOLS.items()
    ]


def call_tool(name: str, arguments: dict) -> dict:
    """Run a tool and return an MCP result. Raises KeyError for unknown tools and
    InvalidParams for bad arguments; every other failure becomes ``isError``."""
    spec = TOOLS[name]
    try:
        return {"content": spec["handler"](arguments), "isError": False}
    except InvalidParams:
        raise
    except (store.ResumeError, pdf.PdfError, ToolError, ValueError) as error:
        return {"isError": True, "content": _text(str(error))}
    except subprocess.TimeoutExpired:
        return {"isError": True, "content": _text("pdfcpu timed out")}
    except Exception:
        LOGGER.exception("mcp tool %s failed", name)
        return {"isError": True, "content": _text("internal error")}
