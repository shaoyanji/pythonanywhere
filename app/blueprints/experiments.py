from flask import Blueprint, jsonify, render_template, request

from app.helpers.response import build_page_title, build_public_patch, wants_json_patch
from app.services.workbench import kelly_fraction, run_kelly, validate_kelly_inputs


experiments_bp = Blueprint("experiments_demo", __name__)


@experiments_bp.route("/experiments/wasm-kelly-criterion/demo", methods=["GET", "POST"])
def wasm_kelly_demo():
    defaults = {"probability": 60, "reward": 50, "risk": 50, "bankroll": 10000}
    values = defaults.copy()
    result = None
    summary = None
    errors = {}

    if request.args:
        try:
            values = {
                "probability": float(request.args.get("probability", defaults["probability"])),
                "reward": float(request.args.get("reward", defaults["reward"])),
                "risk": float(request.args.get("risk", defaults["risk"])),
                "bankroll": float(request.args.get("bankroll", defaults["bankroll"])),
            }
            summary = run_kelly(**values)
            errors = summary["errors"]
            if summary["ok"]:
                result = summary["full_kelly_pct"]
        except (ValueError, TypeError):
            errors = {"invalid": "Invalid input values"}

    if wants_json_patch():
        return jsonify(
            build_public_patch(
                content_template="partials/public/wasm_demo_content.html",
                page_title="Kelly Demo",
                values=values,
                result=result,
                summary=summary,
                errors=errors,
            )
        )

    return render_template(
        "pages/wasm_demo.html",
        values=values,
        result=result,
        summary=summary,
        errors=errors,
    )


@experiments_bp.get("/experiments/wasm-kelly-criterion/demo/calculate")
def wasm_kelly_calculate():
    defaults = {"probability": 60, "reward": 50, "risk": 50, "bankroll": 10000}
    values = defaults.copy()
    result = None
    summary = None
    errors = {}
    try:
        values = {
            "probability": float(request.args.get("probability", defaults["probability"])),
            "reward": float(request.args.get("reward", defaults["reward"])),
            "risk": float(request.args.get("risk", defaults["risk"])),
            "bankroll": float(request.args.get("bankroll", defaults["bankroll"])),
        }
        summary = run_kelly(**values)
        errors = summary["errors"]
        if summary["ok"]:
            result = summary["full_kelly_pct"]
    except (ValueError, TypeError):
        errors = {"invalid": "Invalid input values"}

    return jsonify(
        {
            "#demo-result": {
                "innerHTML": render_template(
                    "partials/public/demo_result.html",
                    values=values,
                    result=result,
                    summary=summary,
                    errors=errors,
                )
            },
            "title": {"textContent": build_page_title("Kelly Demo")},
        }
    )
