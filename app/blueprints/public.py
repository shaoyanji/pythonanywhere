from flask import Blueprint, abort, request

from app.helpers.response import render_public_page
from app.services import workbench
from app.services.content import (
    fetch_experiment,
    fetch_experiments,
    fetch_navigation,
    fetch_page,
    fetch_post,
    fetch_posts,
    fetch_site_settings,
)


public_bp = Blueprint("public", __name__)


DEFAULT_NAV_ITEMS = [
    {"label": "Workbench", "href": "/", "kind": "public"},
    {"label": "Tools", "href": "/tools", "kind": "public"},
    {"label": "Notes", "href": "/notes", "kind": "public"},
    {"label": "About", "href": "/about", "kind": "public"},
]

EMPTY_ABOUT_PAGE = {
    "slug": "about",
    "title": "About the Workbench",
    "body_html": (
        "<p><strong>Shaoyan Ji Workbench</strong> is a small, fast collection of deterministic "
        "engineering utilities hosted on PythonAnywhere.</p>"
        "<p>Every public tool runs in pure Python with zero third-party API calls, zero tracking, "
        "and shareable URLs. Private resume tailoring and CMS authoring remain behind basic auth "
        "under <code>/admin</code>.</p>"
        "<ul>"
        "<li><strong>Zero-DB public surface:</strong> all interactive tools work out of the box even without MySQL populated.</li>"
        "<li><strong>Deterministic math &amp; parsing:</strong> IPv4/IPv6 CIDR math, 5-field cron &amp; systemd timers, Kelly/EV sizing, TF-IDF JD matching, and JWT/hash inspection.</li>"
        "<li><strong>Progressive enhancement:</strong> full server-rendered HTML with lightweight JSON-DOM patching.</li>"
        "</ul>"
    ),
}


def _resolve_navigation() -> list[dict]:
    items = fetch_navigation()
    if not items:
        return list(DEFAULT_NAV_ITEMS)
    hrefs = {item.get("href") for item in items}
    if "/tools" not in hrefs:
        resolved = list(items)
        insert_at = 1 if resolved and resolved[0].get("href") == "/" else 0
        resolved.insert(insert_at, {"label": "Tools", "href": "/tools", "kind": "public"})
        return resolved
    return items


@public_bp.app_context_processor
def inject_site_data():
    settings = fetch_site_settings()
    return {
        "nav_items": _resolve_navigation(),
        "site_settings": settings,
        "workbench_tools": workbench.TOOLS,
    }


@public_bp.route("/")
def home():
    settings = fetch_site_settings()
    category = (request.args.get("category") or "all").strip()
    query = (request.args.get("q") or "").strip()
    tools = workbench.list_tools(category=category, query=query)
    home_page = fetch_page("home")
    featured_posts = fetch_posts(limit=3)
    featured_experiments = fetch_experiments(featured_only=True)
    return render_public_page(
        page_template="pages/home.html",
        content_template="partials/public/home_content.html",
        page_title=None,
        home_page=home_page,
        tools=tools,
        categories=workbench.CATEGORIES,
        active_category=category,
        search_query=query,
        featured_posts=featured_posts,
        featured_experiments=featured_experiments,
        hero_title=settings.get("hero_title", "Engineering Workbench"),
        hero_intro=settings.get(
            "hero_intro",
            "Deterministic utilities for subnet planning, cron & systemd schedules, Kelly sizing, JWT/hash inspection, and explainable JD matching.",
        ),
    )


@public_bp.route("/notes")
def notes_index():
    return render_public_page(
        page_template="pages/notes_index.html",
        content_template="partials/public/notes_index_content.html",
        page_title="Notes",
        posts=fetch_posts(),
    )


@public_bp.route("/notes/<slug>")
def note_detail(slug: str):
    post = fetch_post(slug)
    if not post:
        abort(404)
    return render_public_page(
        page_template="pages/note_detail.html",
        content_template="partials/public/note_detail_content.html",
        page_title=post["title"],
        post=post,
    )


@public_bp.route("/experiments")
def experiments_index():
    return render_public_page(
        page_template="pages/experiments_index.html",
        content_template="partials/public/experiments_index_content.html",
        page_title="Experiments",
        experiments=fetch_experiments(),
        tools=workbench.TOOLS,
    )


@public_bp.route("/experiments/<slug>")
def experiment_detail(slug: str):
    experiment = fetch_experiment(slug)
    if not experiment:
        abort(404)
    return render_public_page(
        page_template="pages/experiment_detail.html",
        content_template="partials/public/experiment_detail_content.html",
        page_title=experiment["title"],
        experiment=experiment,
    )


@public_bp.route("/about")
def about():
    page = fetch_page("about") or EMPTY_ABOUT_PAGE
    return render_public_page(
        page_template="pages/about.html",
        content_template="partials/public/about_content.html",
        page_title=page["title"],
        page=page,
        tools=workbench.TOOLS,
    )
