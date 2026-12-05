
import os
import re
import sys
import json
import uuid
import subprocess
from pathlib import Path
from datetime import datetime

from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, jsonify
)
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

from grammar_checker import check_grammar


# ==========================================
# CONFIGURATION
# ==========================================

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

app = Flask(__name__)

app.secret_key = os.getenv(
    "SECRET_KEY",
    "writeguard-development-secret-change-this"
)

app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

UPLOAD_DIR = BASE_DIR / "documents"
RESULT_DIR = BASE_DIR / "scan_results"
TEMPLATE_DIR = BASE_DIR / "templates"

UPLOAD_DIR.mkdir(exist_ok=True)
RESULT_DIR.mkdir(exist_ok=True)

ALLOWED_EXTENSIONS = {"txt", "pdf", "docx"}


# ==========================================
# FILE HELPERS
# ==========================================

def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in ALLOWED_EXTENSIONS
    )


def save_result(scan_id, data):
    result_path = RESULT_DIR / f"{scan_id}.json"
    temp_path = RESULT_DIR / f"{scan_id}.tmp"

    with open(temp_path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)

    os.replace(temp_path, result_path)


def get_result(scan_id):
    if not re.fullmatch(r"[a-fA-F0-9-]{32,36}", scan_id):
        return None

    result_path = RESULT_DIR / f"{scan_id}.json"

    if not result_path.exists():
        return None

    try:
        with open(result_path, "r", encoding="utf-8") as file:
            return json.load(file)
    except (json.JSONDecodeError, OSError):
        return None


def safe_number(value, default=0):
    try:
        if value is None:
            return default
        return float(value)
    except (ValueError, TypeError):
        return default


# ==========================================
# DOCUMENT TEXT EXTRACTION
# ==========================================

def extract_text(file_path):

    extension = file_path.suffix.lower()

    if extension == ".txt":
        return file_path.read_text(
            encoding="utf-8",
            errors="ignore"
        )

    if extension == ".pdf":
        from PyPDF2 import PdfReader

        reader = PdfReader(str(file_path))

        return "\n".join(
            page.extract_text() or ""
            for page in reader.pages
        )

    if extension == ".docx":
        from docx import Document

        document = Document(str(file_path))

        paragraphs = [
            paragraph.text
            for paragraph in document.paragraphs
        ]

        for table in document.tables:
            for row in table.rows:
                paragraphs.append(
                    " ".join(cell.text for cell in row.cells)
                )

        return "\n".join(paragraphs)

    return ""


# ==========================================
# COPYLEAKS HELPERS
# ==========================================

def extract_scan_id(output):

    patterns = [
        r"Scan ID:\s*([a-fA-F0-9-]+)",
        r"scan_id\s*=\s*([a-fA-F0-9-]+)",
        r"scanId:\s*([a-fA-F0-9-]+)"
    ]

    for pattern in patterns:
        match = re.search(pattern, output)

        if match:
            return match.group(1)

    return None


def get_copyleaks_data(payload):

    if not isinstance(payload, dict):
        return {}

    result = payload.get("result")

    if isinstance(result, dict):
        return result

    return payload


def collect_sources(data):

    sources = []

    for category in [
        "internet",
        "database",
        "batch",
        "repositories"
    ]:

        items = data.get(category, [])

        if isinstance(items, dict):
            items = list(items.values())

        if not isinstance(items, list):
            continue

        for item in items:

            if not isinstance(item, dict):
                continue

            sources.append({
                "title": (
                    item.get("title")
                    or item.get("name")
                    or "Matched Source"
                ),
                "url": item.get("url", ""),
                "matched_words": item.get("matchedWords", 0),
                "identical_words": item.get("identicalWords", 0),
                "similar_words": item.get("similarWords", 0),
                "id": item.get("id", "")
            })

    return sources


# ==========================================
# DASHBOARD
# ==========================================

@app.route("/")
def index():
    return redirect(url_for("dashboard"))


@app.route("/dashboard")
def dashboard():

    documents = []

    for path in RESULT_DIR.glob("*.json"):

        try:
            with open(path, "r", encoding="utf-8") as file:
                data = json.load(file)

            documents.append(data)

        except (json.JSONDecodeError, OSError):
            continue

    documents.sort(
        key=lambda item: item.get("created_at", ""),
        reverse=True
    )

    total_scans = len(documents)

    completed_scans = sum(
        1 for item in documents
        if item.get("status") == "completed"
    )

    pending_scans = sum(
        1 for item in documents
        if item.get("status") == "pending"
    )

    grammar_checks = sum(
        1 for item in documents
        if item.get("grammar_checked")
    )

    return render_template(
        "dashboard.html",
        documents=documents[:5],
        total_scans=total_scans,
        completed_scans=completed_scans,
        pending_scans=pending_scans,
        grammar_checks=grammar_checks
    )


# ==========================================
# UPLOAD PAGE
# ==========================================

@app.route("/plagiarism")
def plagiarism():

    return render_template("index.html")


# ==========================================
# UPLOAD DOCUMENT
# ==========================================

@app.route("/upload", methods=["POST"])
def upload_file():

    uploaded_file = request.files.get("document")

    if not uploaded_file or not uploaded_file.filename:
        flash("Please select a document.", "error")
        return redirect(url_for("plagiarism"))

    if not allowed_file(uploaded_file.filename):
        flash("Only TXT, PDF and DOCX files are supported.", "error")
        return redirect(url_for("plagiarism"))

    original_name = secure_filename(uploaded_file.filename)

    if not original_name:
        flash("Invalid filename.", "error")
        return redirect(url_for("plagiarism"))

    scan_id = uuid.uuid4().hex

    filename = f"{scan_id}_{original_name}"
    file_path = UPLOAD_DIR / filename

    uploaded_file.save(file_path)

    try:
        document_text = extract_text(file_path)

        if not document_text.strip():
            flash(
                "No readable text found. Scanned PDFs may require OCR.",
                "error"
            )
            return redirect(url_for("plagiarism"))

        total_words = len(document_text.split())

        grammar_data = check_grammar(document_text)

        scan_data = {
            "scan_id": scan_id,
            "document_name": original_name,
            "file_path": str(file_path),
            "status": "pending",
            "plagiarism_percentage": None,
            "total_words": total_words,
            "total_characters": len(document_text),
            "identical_words": 0,
            "minor_changed_words": 0,
            "related_meaning_words": 0,
            "sources": [],
            "grammar_errors": grammar_data.get("errors", []),
            "grammar_count": grammar_data.get("total_errors", 0),
            "grammar_success": grammar_data.get("success", False),
            "grammar_checked": True,
            "writing_score": None,
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat()
        }

        # Save BEFORE submitting, preventing webhook race condition.
        save_result(scan_id, scan_data)

        submit_script = BASE_DIR / "submit_test.py"

        process = subprocess.run(
            [
                sys.executable,
                str(submit_script),
                str(file_path),
                scan_id
            ],
            capture_output=True,
            text=True,
            timeout=180,
            cwd=str(BASE_DIR)
        )

        if process.returncode != 0:

            scan_data["status"] = "error"
            scan_data["error"] = (
                process.stderr.strip()
                or "Copyleaks submission failed."
            )

            save_result(scan_id, scan_data)

            flash(scan_data["error"], "error")

            return redirect(url_for("report", scan_id=scan_id))

        scan_data["submission_message"] = process.stdout.strip()

        save_result(scan_id, scan_data)

        return redirect(url_for("report", scan_id=scan_id))

    except subprocess.TimeoutExpired:

        scan_data = get_result(scan_id) or {
            "scan_id": scan_id,
            "document_name": original_name
        }

        scan_data["status"] = "error"
        scan_data["error"] = "Copyleaks submission timed out."

        save_result(scan_id, scan_data)

        return redirect(url_for("report", scan_id=scan_id))

    except Exception as error:

        scan_data = get_result(scan_id) or {
            "scan_id": scan_id,
            "document_name": original_name
        }

        scan_data["status"] = "error"
        scan_data["error"] = str(error)

        save_result(scan_id, scan_data)

        return redirect(url_for("report", scan_id=scan_id))


# ==========================================
# RESULT PAGE
# ==========================================

@app.route("/report/<scan_id>")
def report(scan_id):

    result = get_result(scan_id)

    if not result:
        flash("Scan report not found.", "error")
        return redirect(url_for("dashboard"))

    return render_template(
        "result.html",
        result=result,
        scan_id=scan_id
    )


# ==========================================
# COPYLEAKS WEBHOOK
# ==========================================

@app.route("/webhook/<status>/<scan_id>", methods=["POST"])
@app.route("/webhook/<status>", methods=["POST"])
def copyleaks_webhook(status, scan_id=None):

    payload = request.get_json(silent=True) or {}

    if not scan_id:
        scan_id = (
            payload.get("scanId")
            or payload.get("scan_id")
        )

    if not scan_id:
        return jsonify({
            "success": False,
            "message": "Scan ID missing"
        }), 400

    existing = get_result(scan_id)

    if existing is None:
        return jsonify({
            "success": False,
            "message": "Unknown scan ID"
        }), 404

    data = get_copyleaks_data(payload)

    status = status.lower()

    existing["updated_at"] = datetime.now().isoformat()

    if status == "completed":

        results = data.get("results", {})

        score_data = results.get("score", {})

        if isinstance(score_data, dict):
            score = score_data.get("aggregatedScore")
        else:
            score = None

        existing["plagiarism_percentage"] = (
            safe_number(score, None)
        )

        existing["total_words"] = data.get(
            "totalWords",
            existing.get("total_words", 0)
        )

        existing["identical_words"] = data.get(
            "identicalWords", 0
        )

        existing["minor_changed_words"] = data.get(
            "minorChangedWords", 0
        )

        existing["related_meaning_words"] = data.get(
            "relatedMeaningWords", 0
        )

        existing["sources"] = collect_sources(data)

        existing["result"] = data
        existing["raw_webhook"] = payload

        writing_feedback = data.get(
            "writingFeedback", {}
        )

        if isinstance(writing_feedback, dict):
            existing["writing_score"] = (
                writing_feedback.get("score", {}).get(
                    "overallScore"
                )
            )

        existing["status"] = "completed"

    elif status == "error":

        existing["status"] = "error"
        existing["error"] = (
            data.get("message")
            or data.get("error")
            or "Copyleaks scan failed."
        )

        existing["raw_webhook"] = payload

    else:

        existing["webhook_status"] = status

    save_result(scan_id, existing)

    return jsonify({
        "success": True,
        "scan_id": scan_id,
        "status": existing["status"]
    })


# ==========================================
# SCAN STATUS API
# ==========================================

@app.route("/scan-status/<scan_id>")
def scan_status(scan_id):

    result = get_result(scan_id)

    if not result:
        return jsonify({
            "success": False,
            "message": "Scan not found"
        }), 404

    return jsonify({
        "success": True,
        "scan_id": scan_id,
        "status": result.get("status"),
        "plagiarism_percentage": result.get(
            "plagiarism_percentage"
        ),
        "error": result.get("error")
    })


# ==========================================
# HISTORY
# ==========================================

@app.route("/history")
def history():

    documents = []

    for path in RESULT_DIR.glob("*.json"):

        try:
            with open(path, "r", encoding="utf-8") as file:
                documents.append(json.load(file))

        except (json.JSONDecodeError, OSError):
            continue

    documents.sort(
        key=lambda item: item.get("created_at", ""),
        reverse=True
    )

    return render_template(
        "history.html",
        documents=documents
    )


# ==========================================
# OTHER PAGES
# ==========================================

@app.route("/grammar")
def grammar():
    return redirect(url_for("plagiarism"))


@app.route("/ai-detector")
def ai_detector():
    return redirect(url_for("dashboard"))


@app.route("/writing-assistant")
def writing_assistant():
    return redirect(url_for("dashboard"))


@app.route("/health")
def health():
    return jsonify({
        "success": True,
        "application": "WriteGuard",
        "status": "running"
    })


# ==========================================
# ERROR HANDLERS
# ==========================================

@app.errorhandler(404)
def not_found(error):
    return "Page not found", 404


@app.errorhandler(413)
def file_too_large(error):

    flash("Maximum upload size is 10 MB.", "error")

    return redirect(url_for("plagiarism"))


# ==========================================
# RUN APPLICATION
# ==========================================

if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=int(os.getenv("PORT", "5000")),
        debug=False
    )
