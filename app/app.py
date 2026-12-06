"""Job Agent web app.

Pipeline for every search:  search agent -> match agent -> database.

Pages:  GET /  (form + history)   POST /search   GET /searches/<id>
API:    GET /health   POST /api/search   GET /api/searches/<id>
"""
import logging

from flask import Flask, abort, jsonify, redirect, render_template, request, url_for

import db
from agents.match_agent import get_scorer, load_profile
from agents.search_agent import get_source
from models import SearchRequest

JOB_TYPES = {"", "full-time", "part-time", "contract"}


def parse_request(data) -> SearchRequest:
    query = (data.get("query") or "").strip()
    if not query:
        abort(400, "query is required")
    job_type = data.get("job_type") or ""
    if job_type not in JOB_TYPES:
        abort(400, f"job_type must be one of {sorted(JOB_TYPES)}")
    remote = data.get("remote") in (True, "true", "on", "1")
    try:
        limit = max(1, min(20, int(data.get("limit") or 10)))
    except ValueError:
        limit = 10
    return SearchRequest(query=query, city=(data.get("city") or "").strip(),
                         remote=remote, job_type=job_type, limit=limit)


def create_app() -> Flask:
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = Flask(__name__)
    db.init_db()
    source = get_source()
    scorer = get_scorer(load_profile())
    app.logger.info("Job source: %s, scorer: %s", source.name, scorer.name)

    def run_search(req: SearchRequest) -> int:
        jobs = source.search(req)
        jobs = scorer.score(jobs, req)
        return db.save_search(req, source.name, jobs)

    @app.get("/health")
    def health():
        try:
            db.ping()
        except Exception:
            return jsonify(status="error", db="unreachable"), 503
        return jsonify(status="ok", db="ok", source=source.name, scorer=scorer.name)

    @app.get("/")
    def index():
        return render_template("index.html", searches=db.list_searches(),
                               source=source.name)

    @app.post("/search")
    def search_form():
        search_id = run_search(parse_request(request.form))
        return redirect(url_for("search_page", search_id=search_id))

    @app.get("/searches/<int:search_id>")
    def search_page(search_id):
        search, jobs = db.get_search(search_id)
        if search is None:
            abort(404)
        return render_template("results.html", search=search, jobs=jobs)

    @app.post("/api/search")
    def search_api():
        search_id = run_search(parse_request(request.get_json(silent=True) or {}))
        search, jobs = db.get_search(search_id)
        return jsonify(search_id=search_id, source=search["source"],
                       jobs=jobs), 201

    @app.get("/api/searches/<int:search_id>")
    def search_api_get(search_id):
        search, jobs = db.get_search(search_id)
        if search is None:
            abort(404)
        return jsonify(search=search, jobs=jobs)

    @app.errorhandler(Exception)
    def on_error(err):
        code = getattr(err, "code", 500)
        if code == 500:
            app.logger.exception("Unhandled error")
        message = getattr(err, "description", "Internal error")
        if request.path.startswith("/api/") or request.path == "/health":
            return jsonify(error=message), code
        return render_template("error.html", code=code, message=message), code

    return app
