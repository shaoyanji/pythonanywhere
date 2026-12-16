"""Pure-Python interactive engineering tools for the public workbench.

Every tool is stateless, deterministic, and built on the Python standard library
plus the repo's existing TF-IDF resume analyzer. None of these functions touch
MySQL or private ``variants/`` files.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote, unquote

from app.services.resume import analysis as resume_analysis

MAX_SUBNET_PREVIEW = 64
MAX_CRON_SEARCH_DAYS = 366 * 4
MAX_JD_CHARS = 12_000
MAX_RESUME_CHARS = 12_000
MAX_RESUME_LINES = 150

SAMPLE_JD = (
    "We are hiring an Infrastructure Engineer to operate Kubernetes clusters with Helm, "
    "build Go microservices, maintain Prometheus observability and alert routing, "
    "and manage declarative infrastructure with NixOS and Terraform."
)

SAMPLE_RESUME_TEXT = "\n".join(
    [
        "Operate a fleet of NixOS hosts declared as one flake with per-host deploy gates.",
        "Built Go services for device inventory and health shipped as static binaries.",
        "Configured Prometheus telemetry, structured logging, and alert routing.",
        "Managed Kubernetes workloads, Helm charts, ingress, and rolling upgrades.",
    ]
)

SAMPLE_JWT = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
    "eyJzdWIiOiJlbmdpbmVlci00MiIsIm5hbWUiOiJTaGFveWFuIEppIiwicm9sZSI6InBsYXRmb3JtIiwiaWF0IjoxNzAwMDAwMDAwLCJleHAiOjE5MDAwMDAwMDB9."
    "signature-not-verified-locally"
)

TOOLS: tuple[dict[str, Any], ...] = (
    {
        "slug": "kelly-criterion",
        "name": "Kelly Criterion & EV Sizer",
        "short_name": "Kelly & EV",
        "category": "Quantitative",
        "tagline": "Optimal bet sizing, fractional Kelly tiers, expected value, and breakeven edge.",
        "description": (
            "Compute full, half, and quarter Kelly stake sizes alongside expected value, "
            "payoff ratio, and breakeven probability. Supports shareable query URLs and live updates."
        ),
        "highlights": ["Full / Half / Quarter Kelly", "EV & breakeven edge", "Bankroll sizing"],
        "defaults": {
            "probability": 60,
            "reward": 50,
            "risk": 25,
            "bankroll": 10000,
        },
    },
    {
        "slug": "cidr-planner",
        "name": "CIDR & Subnet Planner",
        "short_name": "CIDR Planner",
        "category": "Networking",
        "tagline": "Inspect IPv4/IPv6 ranges, split prefixes into subnets, and test IP containment.",
        "description": (
            "Parse any IPv4 or IPv6 CIDR block to inspect network boundaries, usable host ranges, "
            "masks, prefix splits, and membership checks without leaving the page."
        ),
        "highlights": ["IPv4 & IPv6", "Prefix splitter", "Containment check"],
        "defaults": {
            "cidr": "10.42.0.0/22",
            "split_prefix": "24",
            "check_ip": "10.42.2.15",
        },
    },
    {
        "slug": "cron-inspector",
        "name": "Cron & Systemd Timer Inspector",
        "short_name": "Cron / Systemd",
        "category": "Operations",
        "tagline": "Explain 5-field cron schedules, preview upcoming UTC runs, and emit systemd timers.",
        "description": (
            "Validate standard 5-field cron expressions or presets (@hourly, @daily, @weekly), "
            "inspect the next firing timestamps in UTC, and generate a matching systemd OnCalendar unit."
        ),
        "highlights": ["Next UTC fire times", "Plain-English summary", "systemd OnCalendar"],
        "defaults": {
            "expression": "*/15 9-17 * * 1-5",
            "count": 8,
        },
    },
    {
        "slug": "jd-matcher",
        "name": "Deterministic JD / Resume Matcher",
        "short_name": "JD Matcher",
        "category": "Career",
        "tagline": "Explainable TF-IDF + synonym matching between a job description and resume text.",
        "description": (
            "Runs the workbench's deterministic synonym-group and TF-IDF cosine matcher in a "
            "stateless public sandbox. Shows exact matched clauses, cosine scores, and uncovered gaps."
        ),
        "highlights": ["Zero-LLM deterministic", "Line-by-line evidence", "Gap detection"],
        "defaults": {
            "jd": SAMPLE_JD,
            "resume_text": SAMPLE_RESUME_TEXT,
        },
    },
    {
        "slug": "token-codec",
        "name": "Encoding, Hash & JWT Inspector",
        "short_name": "Codec & JWT",
        "category": "Text & Auth",
        "tagline": "Decode JWT claims, compute SHA/HMAC digests, and convert Base64, URL, or Hex.",
        "description": (
            "Stateless inspection utilities for everyday debugging: decode JWT header/payload "
            "claims with timestamp checks, generate SHA-256/512 and HMAC-SHA256 digests, or encode/decode text."
        ),
        "highlights": ["JWT claim & expiry check", "SHA-256/512 + HMAC", "Base64 / URL / Hex"],
        "defaults": {
            "mode": "jwt",
            "payload": SAMPLE_JWT,
            "hmac_key": "",
        },
    },
)

TOOL_BY_SLUG: dict[str, dict[str, Any]] = {tool["slug"]: tool for tool in TOOLS}
CATEGORIES: tuple[str, ...] = tuple(dict.fromkeys(tool["category"] for tool in TOOLS))


def list_tools(category: str | None = None, query: str | None = None) -> list[dict[str, Any]]:
    items = list(TOOLS)
    if category and category.lower() != "all":
        wanted = category.strip().lower()
        items = [tool for tool in items if tool["category"].lower() == wanted]
    if query:
        needle = query.strip().lower()
        items = [
            tool
            for tool in items
            if needle in tool["name"].lower()
            or needle in tool["tagline"].lower()
            or needle in tool["category"].lower()
            or any(needle in chip.lower() for chip in tool["highlights"])
        ]
    return items


def get_tool(slug: str) -> dict[str, Any] | None:
    return TOOL_BY_SLUG.get(slug)


# ---------------------------------------------------------------------------
# 1. Kelly Criterion & EV Position Sizer
# ---------------------------------------------------------------------------


def validate_kelly_inputs(
    probability: float,
    reward: float,
    risk: float,
    bankroll: float = 10000.0,
) -> dict[str, str]:
    errors: dict[str, str] = {}
    if not 0 <= probability <= 100:
        errors["probability"] = "Probability must be between 0 and 100."
    if reward < 0:
        errors["reward"] = "Reward must be non-negative."
    if risk < 0:
        errors["risk"] = "Risk must be non-negative."
    if bankroll < 0:
        errors["bankroll"] = "Bankroll must be non-negative."
    return errors


def kelly_fraction(probability: float, reward: float, risk: float) -> float:
    if reward == 0:
        return 0.0
    return probability - ((100.0 - probability) * (risk / reward))


def run_kelly(
    probability: float,
    reward: float,
    risk: float,
    bankroll: float = 10000.0,
) -> dict[str, Any]:
    errors = validate_kelly_inputs(probability, reward, risk, bankroll)
    if errors:
        return {"ok": False, "errors": errors}

    raw_kelly = kelly_fraction(probability, reward, risk)
    clamped = max(0.0, min(100.0, raw_kelly))
    half_kelly = clamped / 2.0
    quarter_kelly = clamped / 4.0

    p = probability / 100.0
    q = 1.0 - p
    expected_value = (p * reward) - (q * risk)
    ev_per_risk = (expected_value / risk) if risk > 0 else None
    odds_ratio = (reward / risk) if risk > 0 else None
    breakeven_prob = (risk / (reward + risk) * 100.0) if (reward + risk) > 0 else 0.0
    edge_pct = probability - breakeven_prob

    if reward == 0:
        verdict = "zero_reward"
        guidance = "Reward is 0, so no positive stake is justified."
    elif raw_kelly <= 0:
        verdict = "no_edge"
        guidance = (
            f"Negative or zero edge ({edge_pct:+.2f} pts vs {breakeven_prob:.1f}% breakeven). "
            "Suggested stake is 0%."
        )
    else:
        verdict = "positive_edge"
        guidance = (
            f"Positive edge ({edge_pct:+.2f} pts above {breakeven_prob:.1f}% breakeven). "
            "Half-Kelly captures ~75% of growth with much lower variance."
        )

    return {
        "ok": True,
        "errors": {},
        "full_kelly_pct": round(raw_kelly, 2),
        "clamped_full_pct": round(clamped, 2),
        "half_kelly_pct": round(half_kelly, 2),
        "quarter_kelly_pct": round(quarter_kelly, 2),
        "expected_value": round(expected_value, 4),
        "ev_per_risk": round(ev_per_risk, 4) if ev_per_risk is not None else None,
        "odds_ratio": round(odds_ratio, 3) if odds_ratio is not None else None,
        "breakeven_prob_pct": round(breakeven_prob, 2),
        "edge_pct": round(edge_pct, 2),
        "bankroll": round(bankroll, 2),
        "stakes": {
            "full": round(bankroll * (clamped / 100.0), 2),
            "half": round(bankroll * (half_kelly / 100.0), 2),
            "quarter": round(bankroll * (quarter_kelly / 100.0), 2),
        },
        "verdict": verdict,
        "guidance": guidance,
    }


# ---------------------------------------------------------------------------
# 2. CIDR & Subnet Planner
# ---------------------------------------------------------------------------


def run_cidr_planner(
    cidr: str,
    split_prefix: str | int | None = None,
    check_ip: str | None = None,
) -> dict[str, Any]:
    raw_cidr = (cidr or "").strip()
    if not raw_cidr:
        return {"ok": False, "errors": {"cidr": "Enter an IPv4 or IPv6 CIDR block (e.g. 10.42.0.0/22)."}}

    try:
        network = ipaddress.ip_network(raw_cidr, strict=False)
    except ValueError as exc:
        return {"ok": False, "errors": {"cidr": f"Invalid CIDR block: {exc}"}}

    errors: dict[str, str] = {}
    num_addresses = network.num_addresses

    if network.version == 4:
        if network.prefixlen == 32:
            usable_hosts = 1
            first_host = str(network.network_address)
            last_host = str(network.network_address)
        elif network.prefixlen == 31:
            usable_hosts = 2
            first_host = str(network.network_address)
            last_host = str(network.broadcast_address)
        else:
            usable_hosts = max(0, num_addresses - 2)
            first_host = str(ipaddress.IPv4Address(int(network.network_address) + 1))
            last_host = str(ipaddress.IPv4Address(int(network.broadcast_address) - 1))
        broadcast = str(network.broadcast_address)
    else:
        usable_hosts = num_addresses
        first_host = str(network.network_address)
        last_host = str(network.broadcast_address)
        broadcast = None

    subnets: list[dict[str, Any]] = []
    total_subnets = 0
    truncated = False
    split_raw = "" if split_prefix is None else str(split_prefix).strip()
    if split_raw:
        try:
            target_prefix = int(split_raw)
        except ValueError:
            errors["split_prefix"] = "Split prefix must be an integer."
        else:
            if target_prefix <= network.prefixlen or target_prefix > network.max_prefixlen:
                errors["split_prefix"] = (
                    f"Split prefix must be between /{network.prefixlen + 1} and /{network.max_prefixlen}."
                )
            else:
                total_subnets = 1 << (target_prefix - network.prefixlen)
                truncated = total_subnets > MAX_SUBNET_PREVIEW
                for idx, sub in enumerate(network.subnets(new_prefix=target_prefix)):
                    if idx >= MAX_SUBNET_PREVIEW:
                        break
                    subnets.append(
                        {
                            "cidr": str(sub),
                            "network": str(sub.network_address),
                            "broadcast": str(sub.broadcast_address) if sub.version == 4 else "—",
                            "addresses": sub.num_addresses,
                        }
                    )

    check_result = None
    check_raw = (check_ip or "").strip()
    if check_raw:
        try:
            if "/" in check_raw:
                candidate_net = ipaddress.ip_network(check_raw, strict=False)
                if candidate_net.version != network.version:
                    errors["check_ip"] = f"IP version mismatch (IPv{candidate_net.version} vs IPv{network.version})."
                else:
                    check_result = {
                        "input": check_raw,
                        "normalized": str(candidate_net),
                        "kind": "subnet",
                        "contained": candidate_net.subnet_of(network),
                    }
            else:
                candidate_ip = ipaddress.ip_address(check_raw)
                if candidate_ip.version != network.version:
                    errors["check_ip"] = f"IP version mismatch (IPv{candidate_ip.version} vs IPv{network.version})."
                else:
                    check_result = {
                        "input": check_raw,
                        "normalized": str(candidate_ip),
                        "kind": "address",
                        "contained": candidate_ip in network,
                    }
        except ValueError as exc:
            errors["check_ip"] = f"Invalid IP or subnet: {exc}"

    return {
        "ok": not errors,
        "errors": errors,
        "version": network.version,
        "normalized": str(network),
        "network_address": str(network.network_address),
        "broadcast_address": broadcast,
        "netmask": str(network.netmask),
        "hostmask": str(network.hostmask),
        "prefixlen": network.prefixlen,
        "max_prefixlen": network.max_prefixlen,
        "num_addresses": num_addresses,
        "usable_hosts": usable_hosts,
        "first_host": first_host,
        "last_host": last_host,
        "flags": {
            "private": network.is_private,
            "global": network.is_global,
            "loopback": network.is_loopback,
            "link_local": network.is_link_local,
            "multicast": network.is_multicast,
        },
        "subnets": subnets,
        "total_subnets": total_subnets,
        "subnets_truncated": truncated,
        "check_result": check_result,
    }


# ---------------------------------------------------------------------------
# 3. Cron & Systemd Timer Inspector
# ---------------------------------------------------------------------------

_CRON_MACROS: dict[str, str] = {
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}

_MONTH_NAMES = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

_DOW_NAMES = {
    "sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6,
}

_SYSTEMD_DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]


def _parse_cron_field(
    expr: str,
    minimum: int,
    maximum: int,
    names: dict[str, int] | None = None,
    is_dow: bool = False,
) -> set[int]:
    values: set[int] = set()
    for part in expr.split(","):
        token = part.strip().lower()
        if not token:
            raise ValueError(f"Empty token in '{expr}'.")

        step = 1
        if "/" in token:
            base, step_str = token.split("/", 1)
            if not step_str.isdigit() or int(step_str) <= 0:
                raise ValueError(f"Invalid step '{step_str}' in '{expr}'.")
            step = int(step_str)
        else:
            base = token

        if base == "*":
            start, end = minimum, maximum
        elif "-" in base:
            left_s, right_s = base.split("-", 1)
            start = _parse_cron_atom(left_s, minimum, maximum, names, is_dow)
            end = _parse_cron_atom(right_s, minimum, maximum, names, is_dow)
            if start > end:
                raise ValueError(f"Range start > end in '{part}'.")
        else:
            start = _parse_cron_atom(base, minimum, maximum, names, is_dow)
            end = maximum if "/" in token else start

        for val in range(start, end + 1, step):
            values.add(0 if (is_dow and val == 7) else val)

    if not values:
        raise ValueError(f"Field '{expr}' matched no values.")
    return values


def _parse_cron_atom(
    atom: str,
    minimum: int,
    maximum: int,
    names: dict[str, int] | None,
    is_dow: bool,
) -> int:
    if names and atom in names:
        return names[atom]
    if not atom.isdigit():
        raise ValueError(f"Invalid cron value '{atom}'.")
    val = int(atom)
    max_allowed = 7 if is_dow else maximum
    if val < minimum or val > max_allowed:
        raise ValueError(f"Value {val} out of range [{minimum}, {max_allowed}].")
    return val


def _format_systemd_numeric(
    expr: str,
    minimum: int,
    maximum: int,
    names: dict[str, int] | None = None,
) -> str:
    if expr.strip() == "*":
        return "*"
    formatted: list[str] = []
    for part in expr.split(","):
        token = part.strip().lower()
        step_str = None
        if "/" in token:
            base, step_str = token.split("/", 1)
        else:
            base = token

        if base == "*":
            formatted.append(f"{minimum}/{step_str}" if step_str else "*")
        elif "-" in base:
            left_s, right_s = base.split("-", 1)
            start = _parse_cron_atom(left_s, minimum, maximum, names, False)
            end = _parse_cron_atom(right_s, minimum, maximum, names, False)
            if step_str:
                step = int(step_str)
                formatted.extend(str(v) for v in range(start, end + 1, step))
            else:
                formatted.append(f"{start}..{end}")
        else:
            start = _parse_cron_atom(base, minimum, maximum, names, False)
            if step_str:
                step = int(step_str)
                formatted.extend(str(v) for v in range(start, maximum + 1, step))
            else:
                formatted.append(str(start))
    return ",".join(formatted)


def _format_systemd_dow(dow: str) -> str:
    if dow.strip() == "*":
        return ""
    vals = sorted(_parse_cron_field(dow, 0, 6, _DOW_NAMES, is_dow=True))
    if len(vals) == 7:
        return ""
    ranges: list[str] = []
    start = prev = vals[0]
    for val in vals[1:]:
        if val == prev + 1:
            prev = val
        else:
            ranges.append(
                f"{_SYSTEMD_DOW[start]}..{_SYSTEMD_DOW[prev]}"
                if prev > start
                else _SYSTEMD_DOW[start]
            )
            start = prev = val
    ranges.append(
        f"{_SYSTEMD_DOW[start]}..{_SYSTEMD_DOW[prev]}"
        if prev > start
        else _SYSTEMD_DOW[start]
    )
    return ",".join(ranges)


def _cron_to_systemd_rules(
    minute: str,
    hour: str,
    dom: str,
    month: str,
    dow: str,
) -> list[str]:
    min_s = _format_systemd_numeric(minute, 0, 59)
    hour_s = _format_systemd_numeric(hour, 0, 23)
    dom_s = _format_systemd_numeric(dom, 1, 31)
    mon_s = _format_systemd_numeric(month, 1, 12, _MONTH_NAMES)
    dow_s = _format_systemd_dow(dow)

    time_part = f"{hour_s}:{min_s}:00"
    dom_restricted = not dom.strip().startswith("*")
    dow_restricted = not dow.strip().startswith("*")

    # Vixie cron ORs day-of-month and day-of-week when both are restricted;
    # systemd OnCalendar ANDs them, so emit two OnCalendar rules to match cron.
    if dom_restricted and dow_restricted and dow_s:
        return [
            f"*-{mon_s}-{dom_s} {time_part} UTC",
            f"{dow_s} *-{mon_s}-* {time_part} UTC",
        ]

    prefix = f"{dow_s} " if dow_s else ""
    return [f"{prefix}*-{mon_s}-{dom_s} {time_part} UTC"]


def _describe_cron(minute: str, hour: str, dom: str, month: str, dow: str) -> str:
    pieces = []
    if minute == "*":
        pieces.append("Every minute")
    elif minute.startswith("*/"):
        pieces.append(f"Every {minute[2:]} minutes")
    else:
        pieces.append(f"At minute {minute}")

    if hour == "*":
        pieces.append("of every hour")
    elif hour.startswith("*/"):
        pieces.append(f"every {hour[2:]} hours")
    else:
        pieces.append(f"during hour(s) {hour}")

    if dom != "*":
        pieces.append(f"on day-of-month {dom}")
    if month != "*":
        pieces.append(f"in month(s) {month}")
    if dow != "*":
        pieces.append(f"on weekday(s) {dow}")
    return " ".join(pieces) + " (UTC)."


def _format_relative(delta: timedelta) -> str:
    total_minutes = int(delta.total_seconds() // 60)
    if total_minutes < 60:
        return f"in {total_minutes}m"
    hours, mins = divmod(total_minutes, 60)
    if hours < 24:
        return f"in {hours}h {mins}m"
    days, rem_hours = divmod(hours, 24)
    return f"in {days}d {rem_hours}h"


def run_cron_inspector(
    expression: str,
    count: int = 8,
    now: datetime | None = None,
) -> dict[str, Any]:
    raw = (expression or "").strip()
    if not raw:
        return {"ok": False, "errors": {"expression": "Enter a 5-field cron expression or macro (e.g. @daily)."}}

    count = max(1, min(20, int(count)))
    expanded = _CRON_MACROS.get(raw.lower(), raw)
    parts = expanded.split()
    if len(parts) != 5:
        return {
            "ok": False,
            "errors": {
                "expression": f"Expected 5 fields (minute hour dom month dow), got {len(parts)}."
            },
        }

    m_str, h_str, dom_str, mon_str, dow_str = parts
    try:
        minutes = sorted(_parse_cron_field(m_str, 0, 59))
        hours = sorted(_parse_cron_field(h_str, 0, 23))
        doms = _parse_cron_field(dom_str, 1, 31)
        months = _parse_cron_field(mon_str, 1, 12, _MONTH_NAMES)
        dows = _parse_cron_field(dow_str, 0, 6, _DOW_NAMES, is_dow=True)
    except ValueError as exc:
        return {"ok": False, "errors": {"expression": str(exc)}}

    dom_restricted = not dom_str.startswith("*")
    dow_restricted = not dow_str.startswith("*")

    base_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cursor = base_now.replace(second=0, microsecond=0) + timedelta(minutes=1)
    deadline = cursor + timedelta(days=MAX_CRON_SEARCH_DAYS)

    next_runs: list[dict[str, str]] = []
    while len(next_runs) < count and cursor <= deadline:
        if cursor.month not in months:
            next_month = cursor.month + 1
            next_year = cursor.year + (1 if next_month > 12 else 0)
            next_month = 1 if next_month > 12 else next_month
            cursor = cursor.replace(year=next_year, month=next_month, day=1, hour=0, minute=0)
            continue

        # Python weekday(): Mon=0..Sun=6 -> cron dow: Sun=0, Mon=1..Sat=6
        cron_dow = (cursor.weekday() + 1) % 7
        dom_match = cursor.day in doms
        dow_match = cron_dow in dows
        if dom_restricted and dow_restricted:
            day_ok = dom_match or dow_match
        else:
            day_ok = dom_match and dow_match

        if not day_ok:
            cursor = (cursor + timedelta(days=1)).replace(hour=0, minute=0)
            continue

        if cursor.hour not in hours:
            next_hours = [h for h in hours if h > cursor.hour]
            if next_hours:
                cursor = cursor.replace(hour=next_hours[0], minute=minutes[0])
            else:
                cursor = (cursor + timedelta(days=1)).replace(hour=0, minute=0)
            continue

        next_mins = [m for m in minutes if m >= cursor.minute]
        if next_mins:
            fire = cursor.replace(minute=next_mins[0])
            next_runs.append(
                {
                    "iso": fire.strftime("%Y-%m-%d %H:%M UTC"),
                    "weekday": fire.strftime("%a"),
                    "relative": _format_relative(fire - base_now),
                }
            )
            cursor = fire + timedelta(minutes=1)
        else:
            cursor = (cursor + timedelta(hours=1)).replace(minute=0)

    if not next_runs:
        return {
            "ok": False,
            "errors": {"expression": "No matching calendar date within the next 4 years."},
        }

    on_calendar_rules = _cron_to_systemd_rules(m_str, h_str, dom_str, mon_str, dow_str)
    on_calendar = " ; ".join(on_calendar_rules)
    on_calendar_lines = "\n".join(f"OnCalendar={rule}" for rule in on_calendar_rules)
    systemd_unit = (
        "[Unit]\n"
        "Description=Scheduled job\n\n"
        "[Timer]\n"
        f"{on_calendar_lines}\n"
        "Persistent=true\n\n"
        "[Install]\n"
        "WantedBy=timers.target"
    )

    return {
        "ok": True,
        "errors": {},
        "expression": raw,
        "normalized": expanded,
        "fields": [
            {"name": "Minute", "raw": m_str, "range": "0-59"},
            {"name": "Hour", "raw": h_str, "range": "0-23"},
            {"name": "Day of Month", "raw": dom_str, "range": "1-31"},
            {"name": "Month", "raw": mon_str, "range": "1-12"},
            {"name": "Day of Week", "raw": dow_str, "range": "0-6 (Sun=0)"},
        ],
        "human_summary": _describe_cron(m_str, h_str, dom_str, mon_str, dow_str),
        "next_runs": next_runs,
        "systemd_oncalendar": on_calendar,
        "systemd_oncalendar_rules": on_calendar_rules,
        "systemd_unit": systemd_unit,
    }


# ---------------------------------------------------------------------------
# 4. Stateless JD / Resume Keyword Matcher
# ---------------------------------------------------------------------------


def run_jd_matcher(jd_text: str, resume_text: str) -> dict[str, Any]:
    jd_clean = (jd_text or "").strip()
    resume_clean = (resume_text or "").strip()
    errors: dict[str, str] = {}
    if not jd_clean:
        errors["jd"] = "Paste a job description to analyze."
    elif len(jd_clean) > MAX_JD_CHARS:
        errors["jd"] = f"Job description exceeds the {MAX_JD_CHARS:,}-character limit."
    if not resume_clean:
        errors["resume_text"] = "Paste resume bullets or skills to compare against."
    elif len(resume_clean) > MAX_RESUME_CHARS:
        errors["resume_text"] = f"Resume text exceeds the {MAX_RESUME_CHARS:,}-character limit."
    if errors:
        return {"ok": False, "errors": errors}

    bullets = [
        re.sub(r"^[\-\*•\s]+", "", line).strip()
        for line in resume_clean.splitlines()
        if line.strip()
    ]
    if len(bullets) > MAX_RESUME_LINES:
        return {
            "ok": False,
            "errors": {
                "resume_text": f"Resume text exceeds the {MAX_RESUME_LINES}-line limit."
            },
        }
    pseudo_resume = {
        "summary": "",
        "sections": {
            "skills": [],
            "experience": [
                {
                    "company": "Submitted Resume",
                    "role": "Line",
                    "period": "",
                    "bullets": bullets,
                }
            ],
            "projects": [],
            "education": [],
        },
    }
    report = resume_analysis.analyze_job(jd_clean, pseudo_resume)
    bullet_lookup = {
        f"experience/0/bullets/{idx}": text for idx, text in enumerate(bullets)
    }
    enriched_proposals = [
        {
            **proposal,
            "matched_text": bullet_lookup.get(proposal["resume_key"], proposal["label"]),
        }
        for proposal in report["proposals"]
    ]

    total_concepts = len(report["jd_concepts"])
    matched_concepts = len({p["concept"] for p in enriched_proposals})
    coverage_pct = round((matched_concepts / total_concepts) * 100.0, 1) if total_concepts else 0.0

    return {
        "ok": True,
        "errors": {},
        "coverage_pct": coverage_pct,
        "matched_concepts": matched_concepts,
        "total_concepts": total_concepts,
        "threshold": report["threshold"],
        "jd_concepts": report["jd_concepts"],
        "resume_concepts": report["resume_concepts"],
        "proposals": enriched_proposals,
        "gaps": report["gaps"],
        "resume_lines": len(bullets),
    }


# ---------------------------------------------------------------------------
# 5. Encoding, Hash & JWT Inspector
# ---------------------------------------------------------------------------

CODEC_MODES: tuple[tuple[str, str], ...] = (
    ("jwt", "JWT Inspector (decode claims)"),
    ("hash", "Hash & HMAC (SHA-256 / SHA-512)"),
    ("base64_encode", "Base64 Encode"),
    ("base64_decode", "Base64 Decode"),
    ("url_encode", "URL Encode"),
    ("url_decode", "URL Decode"),
    ("hex_encode", "Hex Encode"),
    ("hex_decode", "Hex Decode"),
)


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def _format_unix_claim(value: Any, now_ts: float) -> dict[str, Any] | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        dt = datetime.fromtimestamp(value, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return {
            "raw": value,
            "iso": "Out-of-range timestamp (expected Unix seconds)",
            "is_past": False,
            "invalid": True,
        }
    return {
        "raw": value,
        "iso": dt.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "is_past": value < now_ts,
        "invalid": False,
    }


def run_token_codec(
    mode: str,
    payload: str,
    hmac_key: str = "",
    now: datetime | None = None,
) -> dict[str, Any]:
    valid_modes = {key for key, _ in CODEC_MODES}
    selected = (mode or "jwt").strip()
    if selected not in valid_modes:
        return {"ok": False, "errors": {"mode": f"Unsupported mode '{selected}'."}}

    raw = payload or ""
    if not raw.strip():
        return {"ok": False, "errors": {"payload": "Enter input text or a token to inspect."}}

    if selected == "jwt":
        token = raw.strip()
        segments = token.split(".")
        if len(segments) not in (2, 3):
            return {
                "ok": False,
                "errors": {"payload": "A JWT must have 2 or 3 dot-separated segments."},
            }
        try:
            header = json.loads(_b64url_decode(segments[0]).decode("utf-8"))
            claims = json.loads(_b64url_decode(segments[1]).decode("utf-8"))
        except Exception as exc:
            return {"ok": False, "errors": {"payload": f"Could not decode JWT JSON: {exc}"}}

        if not isinstance(header, dict) or not isinstance(claims, dict):
            return {
                "ok": False,
                "errors": {"payload": "JWT header and payload must both be JSON objects."},
            }

        now_ts = (now or datetime.now(timezone.utc)).timestamp()
        exp_info = _format_unix_claim(claims.get("exp"), now_ts)
        iat_info = _format_unix_claim(claims.get("iat"), now_ts)
        nbf_info = _format_unix_claim(claims.get("nbf"), now_ts)

        return {
            "ok": True,
            "errors": {},
            "mode": selected,
            "header_json": json.dumps(header, indent=2, sort_keys=True),
            "claims_json": json.dumps(claims, indent=2, sort_keys=True),
            "alg": header.get("alg", "unknown"),
            "typ": header.get("typ", "JWT"),
            "has_signature": len(segments) == 3 and bool(segments[2]),
            "exp": exp_info,
            "iat": iat_info,
            "nbf": nbf_info,
        }

    data = raw.encode("utf-8")
    if selected == "hash":
        digests = {
            "SHA-256": hashlib.sha256(data).hexdigest(),
            "SHA-512": hashlib.sha512(data).hexdigest(),
            "SHA-1": hashlib.sha1(data).hexdigest(),
            "MD5": hashlib.md5(data).hexdigest(),
        }
        if hmac_key:
            digests["HMAC-SHA256"] = hmac.new(
                hmac_key.encode("utf-8"), data, hashlib.sha256
            ).hexdigest()
        return {
            "ok": True,
            "errors": {},
            "mode": selected,
            "byte_length": len(data),
            "char_length": len(raw),
            "digests": digests,
        }

    try:
        if selected == "base64_encode":
            output = base64.b64encode(data).decode("ascii")
        elif selected == "base64_decode":
            cleaned = raw.strip()
            padding = "=" * (-len(cleaned) % 4)
            output = base64.b64decode(cleaned + padding).decode("utf-8")
        elif selected == "url_encode":
            output = quote(raw, safe="")
        elif selected == "url_decode":
            output = unquote(raw)
        elif selected == "hex_encode":
            output = data.hex()
        elif selected == "hex_decode":
            output = bytes.fromhex(re.sub(r"\s+", "", raw)).decode("utf-8")
        else:  # pragma: no cover
            output = ""
    except Exception as exc:
        return {"ok": False, "errors": {"payload": f"Conversion failed: {exc}"}}

    return {
        "ok": True,
        "errors": {},
        "mode": selected,
        "output": output,
        "input_bytes": len(data),
        "output_bytes": len(output.encode("utf-8")),
    }
