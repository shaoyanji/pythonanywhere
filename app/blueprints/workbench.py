"""Public interactive engineering workbench routes."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, abort, jsonify, render_template, request

from app.helpers.response import (
    build_page_title,
    render_public_page,
)
from app.services import workbench

workbench_bp = Blueprint("workbench", __name__)


def _read_param(name: str, default: Any) -> Any:
    if request.method == "POST" and name in request.form:
        return request.form.get(name, default)
    if name in request.args:
        return request.args.get(name, default)
    return default


def _parse_float(raw: Any, default: float, field: str, errors: dict[str, str]) -> float:
    try:
        return float(raw)
    except (TypeError, ValueError):
        errors[field] = f"Enter a valid number for {field}."
        return default


def _parse_int(raw: Any, default: int, field: str, errors: dict[str, str]) -> int:
    try:
        return int(raw)
    except (TypeError, ValueError):
        errors[field] = f"Enter a whole number for {field}."
        return default


def _evaluate_tool(slug: str) -> tuple[dict[str, Any], dict[str, Any]]:
    tool = workbench.get_tool(slug)
    if tool is None:
        abort(404)

    defaults = tool["defaults"]

    if slug == "kelly-criterion":
        parse_errors: dict[str, str] = {}
        raw_values = {
            "probability": _read_param("probability", defaults["probability"]),
            "reward": _read_param("reward", defaults["reward"]),
            "risk": _read_param("risk", defaults["risk"]),
            "bankroll": _read_param("bankroll", defaults["bankroll"]),
        }
        probability = _parse_float(raw_values["probability"], defaults["probability"], "probability", parse_errors)
        reward = _parse_float(raw_values["reward"], defaults["reward"], "reward", parse_errors)
        risk = _parse_float(raw_values["risk"], defaults["risk"], "risk", parse_errors)
        bankroll = _parse_float(raw_values["bankroll"], defaults["bankroll"], "bankroll", parse_errors)
        if parse_errors:
            return raw_values, {"ok": False, "errors": parse_errors}
        values = {
            "probability": probability,
            "reward": reward,
            "risk": risk,
            "bankroll": bankroll,
        }
        return values, workbench.run_kelly(**values)

    if slug == "cidr-planner":
        values = {
            "cidr": str(_read_param("cidr", defaults["cidr"])),
            "split_prefix": str(_read_param("split_prefix", defaults["split_prefix"])),
            "check_ip": str(_read_param("check_ip", defaults["check_ip"])),
        }
        return values, workbench.run_cidr_planner(**values)

    if slug == "cron-inspector":
        parse_errors = {}
        raw_count = _read_param("count", defaults["count"])
        count = _parse_int(raw_count, defaults["count"], "count", parse_errors)
        values = {
            "expression": str(_read_param("expression", defaults["expression"])),
            "count": raw_count if parse_errors else max(1, min(20, count)),
        }
        if parse_errors:
            return values, {"ok": False, "errors": parse_errors}
        return values, workbench.run_cron_inspector(values["expression"], count=values["count"])

    if slug == "jd-matcher":
        values = {
            "jd": str(_read_param("jd", defaults["jd"])),
            "resume_text": str(_read_param("resume_text", defaults["resume_text"])),
        }
        return values, workbench.run_jd_matcher(values["jd"], values["resume_text"])

    if slug == "token-codec":
        values = {
            "mode": str(_read_param("mode", defaults["mode"])),
            "payload": str(_read_param("payload", defaults["payload"])),
            "hmac_key": str(_read_param("hmac_key", defaults["hmac_key"])),
        }
        return values, workbench.run_token_codec(
            mode=values["mode"],
            payload=values["payload"],
            hmac_key=values["hmac_key"],
        )

    abort(404)


@workbench_bp.get("/tools")
def tools_index():
    category = (request.args.get("category") or "all").strip()
    query = (request.args.get("q") or "").strip()
    tools = workbench.list_tools(category=category, query=query)
    return render_public_page(
        page_template="pages/tools_index.html",
        content_template="partials/public/tools_index_content.html",
        page_title="Tools",
        tools=tools,
        categories=workbench.CATEGORIES,
        active_category=category,
        search_query=query,
    )


@workbench_bp.route("/tools/<slug>", methods=["GET", "POST"])
def tool_detail(slug: str):
    tool = workbench.get_tool(slug)
    if tool is None:
        abort(404)

    values, result = _evaluate_tool(slug)
    return render_public_page(
        page_template="pages/tool_detail.html",
        content_template="partials/public/tool_detail_content.html",
        page_title=tool["name"],
        tool=tool,
        all_tools=workbench.TOOLS,
        values=values,
        result=result,
        codec_modes=workbench.CODEC_MODES,
    )


@workbench_bp.route("/tools/<slug>/run", methods=["GET", "POST"])
def tool_run(slug: str):
    tool = workbench.get_tool(slug)
    if tool is None:
        abort(404)

    values, result = _evaluate_tool(slug)
    html = render_template(
        f"partials/tools/{slug.replace('-', '_')}_result.html",
        tool=tool,
        values=values,
        result=result,
    )
    return jsonify(
        {
            "#tool-result": {"innerHTML": html},
            "title": {"textContent": build_page_title(tool["name"])},
        }
    )
