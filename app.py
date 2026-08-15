"""Flask backend for the Job Search Voice Bot.

Serves the single-page voice UI and a small JSON/file API:
  POST /api/search  - accepts a spoken/typed request (+ optional resume file),
                      crawls job sources, scores postings, returns JSON.
  POST /api/export  - turns a result set into a downloadable Excel sheet.
  GET  /api/health  - liveness + source status.

The browser transcribes speech with the Web Speech API and posts the text here.
"""

import json

from flask import Flask, jsonify, render_template, request, send_file
import io

# Load a local .env (Adzuna keys etc.) if python-dotenv is installed. Optional —
# the app runs fine without it; env vars can also be exported directly.
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from job_service import JobService, COMPANY_TYPE_LABELS
from excel_export import build_workbook
import resume_parser

app = Flask(__name__)
service = JobService()

# Cap resume uploads so a huge file can't exhaust memory.
MAX_RESUME_BYTES = 8 * 1024 * 1024  # 8 MB
app.config["MAX_CONTENT_LENGTH"] = MAX_RESUME_BYTES + 1024 * 1024


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/search", methods=["POST"])
def search():
    """Run a job search from a spoken/typed request and optional resume.

    Accepts multipart/form-data (fields: q, resume, live) so the resume file can
    ride along, or a plain JSON body ({"q": ..., "live": ...}) when there's no
    file.
    """
    text, use_live, resume_file = _read_request()

    resume_skills, resume_years, resume_note = [], None, None
    if resume_file is not None:
        data = resume_file.read(MAX_RESUME_BYTES + 1)
        if len(data) > MAX_RESUME_BYTES:
            resume_note = "Resume too large (over 8 MB) — skipped."
        else:
            resume_text = resume_parser.extract_text(resume_file.filename, data)
            resume_skills = resume_parser.extract_skills(resume_text,
                                                         service.skill_vocab)
            resume_years = resume_parser.extract_years(resume_text)
            resume_note = (f"Read resume: found {len(resume_skills)} skill(s)"
                           + (f", ~{resume_years} yrs experience"
                              if resume_years is not None else "") + ".")

    parsed = service.parse_query(text, resume_skills=resume_skills,
                                 resume_years=resume_years)
    searched = service.search(parsed, live=use_live)
    spoken = service.build_spoken_summary(parsed, searched)

    return jsonify({
        "query": text,
        "parsed": parsed,
        "resume": {
            "skills": resume_skills,
            "years": resume_years,
            "note": resume_note,
        },
        "source": searched["source"],
        "sources_used": searched["sources_used"],
        "count_considered": searched["count_considered"],
        "results": searched["results"],
        "spoken": spoken,
    })


@app.route("/api/export", methods=["POST"])
def export():
    """Build an Excel sheet from a result set the client already has."""
    payload = request.get_json(silent=True) or {}
    results = payload.get("results") or []
    query_text = payload.get("query", "")
    if not results:
        return jsonify({"error": "No results to export."}), 400

    xlsx = build_workbook(results, query_text)
    return send_file(
        io.BytesIO(xlsx),
        mimetype=("application/vnd.openxmlformats-officedocument"
                  ".spreadsheetml.sheet"),
        as_attachment=True,
        download_name="job_matches.xlsx",
    )


@app.route("/api/health")
def health():
    return jsonify({
        "status": "ok",
        "snapshot_jobs": len(service.snapshot),
        "sources": [s.name for s in service.aggregator.sources],
        "company_types": COMPANY_TYPE_LABELS,
    })


def _read_request():
    """Extract (text, use_live, resume_file) from JSON or multipart form."""
    if request.content_type and "application/json" in request.content_type:
        body = request.get_json(silent=True) or {}
        return body.get("q", ""), str(body.get("live", "1")) != "0", None
    text = request.form.get("q", "")
    use_live = request.form.get("live", "1") != "0"
    resume_file = request.files.get("resume")
    if resume_file and not resume_file.filename:
        resume_file = None
    return text, use_live, resume_file


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
