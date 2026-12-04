
import os
import sys
import re
import json
import uuid
import subprocess
import traceback

from pathlib import Path
from datetime import datetime

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    jsonify
)

from werkzeug.utils import secure_filename
from dotenv import load_dotenv

from grammar_checker import check_grammar


# ==========================================
# 1. CONFIGURATION
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

app = Flask(__name__)

app.secret_key = os.getenv(
    "SECRET_KEY",
    "writeguard-development-secret"
)

app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

DOCUMENTS_DIR = BASE_DIR / "documents"
RESULTS_DIR = BASE_DIR / "scan_results"

SUBMIT_SCRIPT = BASE_DIR / "submit_test.py"

ALLOWED_EXTENSIONS = {"txt", "pdf", "docx"}

DOCUMENTS_DIR.mkdir(exist_ok=True)
RESULTS_DIR.mkdir(exist_ok=True)


# ==========================================
# 2. HELPER FUNCTIONS
# ==========================================

def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in ALLOWED_EXTENSIONS
    )


def save_result(scan_id, data):

    result_file = RESULTS_DIR / f"{scan_id}.json"

    with open(result_file, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)


def get_result(scan_id):

    result_file = RESULTS_DIR / f"{scan_id}.json"

    if not result_file.exists():
        return None

    with open(result_file, "r", encoding="utf-8") as file:
        return json.load(file)


def safe_number(value, default=0):

    try:

        if value is None or isinstance(value, bool):
            return default

        number = float(value)

        if not (number == number):
            return default

        if number in (float("inf"), float("-inf")):
            return default

        return number

    except (ValueError, TypeError):
        return default


def extract_scan_id(output):

    patterns = [
        r"Scan ID:\s*([a-fA-F0-9-]+)",
        r"scan_id\s*[:=]\s*['\"]?([a-fA-F0-9-]+)",
        r"scanId\s*[:=]\s*['\"]?([a-fA-F0-9-]+)"
    ]

    for pattern in patterns:

        match = re.search(pattern, output, re.IGNORECASE)

        if match:
            return match.group(1)

    return None


def normalize_grammar(grammar_result):

    if not isinstance(grammar_result, dict):
        grammar_result = {}

    errors = (
        grammar_result.get("grammar_errors")
        or grammar_result.get("errors")
        or []
    )

    if not isinstance(errors, list):
        errors = []

    error_count = grammar_result.get(
        "grammar_error_count",
        grammar_result.get("total_errors", len(errors))
    )

    success = grammar_result.get(
        "grammar_success",
        grammar_result.get("success", True)
    )

    error_message = grammar_result.get(
        "grammar_error_message",
        grammar_result.get("error", "")
    )

    return {
        "grammar_errors": errors,
        "grammar_error_count": safe_number(
            error_count,
            len(errors)
        ),
        "grammar_success": bool(success),
        "grammar_error_message": error_message
    }


def get_copyleaks_data(payload):

    """
    Handles both possible response structures:

    1. payload.scannedDocument
    2. payload.result.scannedDocument
    """

    if not isinstance(payload, dict):
        return {}

    nested = payload.get("result")

    if isinstance(nested, dict):

        if (
            "scannedDocument" in nested
            or "results" in nested
            or "writingFeedback" in nested
        ):
            return nested

    return payload


def collect_sources(results):

    sources = []

    source_types = [
        "internet",
        "database",
        "batch",
        "repositories"
    ]

    for source_type in source_types:

        source_list = results.get(source_type) or []

        if not isinstance(source_list, list):
            continue

        for source in source_list:

            if not isinstance(source, dict):
                continue

            sources.append({

                "type": source_type,

                "title": source.get(
                    "title",
                    "Unknown Source"
                ),

                "url": source.get("url", ""),

                "matched_words": safe_number(
                    source.get(
                        "matchedWords",
                        source.get("matched_words", 0)
                    )
                ),

                "identical_words": safe_number(
                    source.get("identicalWords", 0)
                ),

                "similar_words": safe_number(
                    source.get("similarWords", 0)
                ),

                "id": source.get("id", "")

            })

    return sources


# ==========================================
# 3. DOCUMENT TEXT EXTRACTION
# ==========================================

def extract_document_text(file_path):

    extension = file_path.suffix.lower()

    if extension == ".txt":

        return file_path.read_text(
            encoding="utf-8",
            errors="ignore"
        )

    elif extension == ".pdf":

        from PyPDF2 import PdfReader

        reader = PdfReader(str(file_path))

        return "\n".join(
            page.extract_text() or ""
            for page in reader.pages
        )

    elif extension == ".docx":

        from docx import Document

        document = Document(str(file_path))

        return "\n".join(
            paragraph.text
            for paragraph in document.paragraphs
        )

    return ""


# ==========================================
# 4. HOME & DASHBOARD
# ==========================================

@app.route("/")
def home():

    return redirect(url_for("dashboard"))


@app.route("/dashboard")
def dashboard():

    documents = []

    for file in RESULTS_DIR.glob("*.json"):

        try:

            with open(file, "r", encoding="utf-8") as f:
                documents.append(json.load(f))

        except (OSError, json.JSONDecodeError):
            continue

    total_scans = len(documents)

    completed_scans = sum(
        1 for item in documents
        if item.get("status") == "completed"
    )

    pending_scans = sum(
        1 for item in documents
        if item.get("status") == "pending"
    )

    documents.sort(
        key=lambda item: item.get("created_at", ""),
        reverse=True
    )

    return render_template(
        "dashboard.html",
        total_scans=total_scans,
        completed_scans=completed_scans,
        pending_scans=pending_scans,
        documents=documents[:5]
    )


# ==========================================
# 5. PLAGIARISM CHECKER PAGE
# ==========================================

@app.route("/plagiarism")
def plagiarism():

    return render_template(
        "index.html",
        scan_id=None,
        scan_submitted=False,
        submission_failed=False
    )


# ==========================================
# 6. DOCUMENT UPLOAD + ANALYSIS
# ==========================================

@app.route("/upload", methods=["POST"])
def upload_file():

    try:

        uploaded_file = request.files.get("document")

        if not uploaded_file or uploaded_file.filename == "":

            flash("Please select a document.", "error")

            return redirect(url_for("plagiarism"))

        if not allowed_file(uploaded_file.filename):

            flash(
                "Only TXT, PDF and DOCX files are allowed.",
                "error"
            )

            return redirect(url_for("plagiarism"))

        original_filename = secure_filename(
            uploaded_file.filename
        )

        unique_filename = (
            uuid.uuid4().hex[:10] + "_" + original_filename
        )

        file_path = DOCUMENTS_DIR / unique_filename

        uploaded_file.save(file_path)

        print("\nDOCUMENT UPLOADED:", original_filename)

        # ----------------------------------
        # EXTRACT TEXT
        # ----------------------------------

        document_text = extract_document_text(file_path)

        if not document_text.strip():

            raise ValueError(
                "No readable text found in the document."
            )

        total_words = len(document_text.split())

        characters = len(document_text)

        print("TOTAL WORDS:", total_words)

        # ----------------------------------
        # GRAMMAR CHECKER
        # ----------------------------------

        print("\nRUNNING GRAMMAR CHECKER...")

        raw_grammar_result = check_grammar(document_text)

        grammar_data = normalize_grammar(
            raw_grammar_result
        )

        print("GRAMMAR ERROR COUNT:")
        print(grammar_data["grammar_error_count"])

        # ----------------------------------
        # COPYLEAKS SUBMISSION
        # ----------------------------------

        if not SUBMIT_SCRIPT.exists():

            raise FileNotFoundError(
                "submit_test.py not found."
            )

        process = subprocess.run(
            [
                sys.executable,
                str(SUBMIT_SCRIPT),
                str(file_path)
            ],
            capture_output=True,
            text=True,
            timeout=180,
            cwd=str(BASE_DIR)
        )

        output = process.stdout or ""

        error_output = process.stderr or ""

        print("\nCOPYLEAKS OUTPUT:")
        print(output)

        if process.returncode != 0:

            print("\nCOPYLEAKS ERROR:")
            print(error_output)

            return render_template(
                "index.html",
                scan_id=None,
                scan_submitted=False,
                submission_failed=True,
                error_message=(
                    error_output
                    or output
                    or "Copyleaks submission failed."
                )
            )

        # ----------------------------------
        # GET SCAN ID
        # ----------------------------------

        scan_id = extract_scan_id(output)

        if not scan_id:

            return render_template(
                "index.html",
                scan_id=None,
                scan_submitted=False,
                submission_failed=True,
                error_message="Copyleaks Scan ID not found."
            )

        # ----------------------------------
        # SAVE INITIAL RESULT
        # ----------------------------------

        scan_data = {

            "scan_id": scan_id,

            "filename": original_filename,

            "saved_filename": unique_filename,

            "status": "pending",

            "plagiarism_percentage": None,

            "total_words": total_words,

            "total_characters": characters,

            "identical_words": 0,

            "minor_changed_words": 0,

            "related_meaning_words": 0,

            "grammar_errors": grammar_data[
                "grammar_errors"
            ],

            "grammar_error_count": grammar_data[
                "grammar_error_count"
            ],

            "grammar_success": grammar_data[
                "grammar_success"
            ],

            "grammar_error_message": grammar_data[
                "grammar_error_message"
            ],

            "sources": [],

            "result": None,

            "created_at": datetime.now().isoformat()

        }

        save_result(scan_id, scan_data)

        print("\nINITIAL RESULT SAVED:", scan_id)

        return redirect(
            url_for("report", scan_id=scan_id)
        )

    except subprocess.TimeoutExpired:

        flash("Copyleaks submission timed out.", "error")

        return redirect(url_for("plagiarism"))

    except Exception as error:

        traceback.print_exc()

        return render_template(
            "index.html",
            scan_id=None,
            scan_submitted=False,
            submission_failed=True,
            error_message=str(error)
        )


# ==========================================
# 7. COMPLETE ANALYSIS REPORT
# ==========================================

@app.route("/report/<scan_id>")
def report(scan_id):

    result = get_result(scan_id)

    if result is None:

        flash("Report not found.", "error")

        return redirect(url_for("dashboard"))

    return render_template(
        "result.html",
        result=result,
        filename=result.get("filename", "Document")
    )


# ==========================================
# 8. COPYLEAKS WEBHOOK
# ==========================================

@app.route("/webhook/<status>", methods=["POST"])
def copyleaks_webhook(status):

    try:

        payload = request.get_json(silent=True) or {}

        if not isinstance(payload, dict):
            payload = {}

        print("\n========== WEBHOOK RECEIVED ==========")

        print("STATUS:", status)

        print(json.dumps(payload, indent=4))

        # ----------------------------------
        # GET COPYLEAKS DATA
        # ----------------------------------

        copyleaks_data = get_copyleaks_data(payload)

        scanned_document = (
            copyleaks_data.get("scannedDocument") or {}
        )

        if not isinstance(scanned_document, dict):
            scanned_document = {}

        scan_id = (
            payload.get("scanId")
            or payload.get("scan_id")
            or copyleaks_data.get("scanId")
            or scanned_document.get("scanId")
        )

        if not scan_id:

            return jsonify({
                "success": False,
                "message": "Scan ID missing"
            }), 400

        scan_data = get_result(scan_id)

        if scan_data is None:

            scan_data = {
                "scan_id": scan_id,
                "filename": "Unknown",
                "created_at": datetime.now().isoformat(),
                "grammar_errors": [],
                "grammar_error_count": 0,
                "grammar_success": False
            }

        normalized_status = status.lower()

        # ----------------------------------
        # COMPLETED WEBHOOK
        # ----------------------------------

        if normalized_status == "completed":

            results = copyleaks_data.get("results") or {}

            if not isinstance(results, dict):
                results = {}

            score_data = results.get("score") or {}

            if not isinstance(score_data, dict):
                score_data = {}

            # ----------------------------------
            # PLAGIARISM SCORE
            # ----------------------------------

            percentage = score_data.get("aggregatedScore")

            if percentage is not None:

                scan_data["plagiarism_percentage"] = safe_number(
                    percentage
                )

            # ----------------------------------
            # DOCUMENT WORD COUNT
            # ----------------------------------

            if scanned_document.get("totalWords") is not None:

                scan_data["total_words"] = safe_number(
                    scanned_document.get("totalWords")
                )

            # ----------------------------------
            # WORD STATISTICS
            # ----------------------------------

            scan_data["identical_words"] = safe_number(
                score_data.get("identicalWords")
            )

            scan_data["minor_changed_words"] = safe_number(
                score_data.get("minorChangedWords")
            )

            scan_data["related_meaning_words"] = safe_number(
                score_data.get("relatedMeaningWords")
            )

            # ----------------------------------
            # SOURCE INFORMATION
            # ----------------------------------

            scan_data["sources"] = collect_sources(results)

            # ----------------------------------
            # SAVE COMPLETE COPYLEAKS RESPONSE
            # ----------------------------------

            scan_data["result"] = copyleaks_data

            # Preserve original webhook too
            scan_data["raw_webhook"] = payload

            # ----------------------------------
            # WRITING FEEDBACK
            # ----------------------------------

            writing_feedback = (
                copyleaks_data.get("writingFeedback") or {}
            )

            if isinstance(writing_feedback, dict):

                writing_score = (
                    writing_feedback.get("score") or {}
                )

                if isinstance(writing_score, dict):

                    scan_data["writing_score"] = (
                        writing_score.get("overallScore")
                    )

            # ----------------------------------
            # ENABLED FEATURES
            # ----------------------------------

            enabled = copyleaks_data.get("enabled") or {}

            if isinstance(enabled, dict):

                scan_data["ai_detection_enabled"] = bool(
                    enabled.get("aiDetection", False)
                )

                scan_data["plagiarism_detection_enabled"] = bool(
                    enabled.get("plagiarismDetection", False)
                )

            scan_data["status"] = "completed"

        # ----------------------------------
        # ERROR WEBHOOK
        # ----------------------------------

        elif normalized_status == "error":

            scan_data["status"] = "error"

            scan_data["error"] = payload

        # ----------------------------------
        # OTHER WEBHOOK STATUS
        # ----------------------------------

        else:

            scan_data["status"] = normalized_status

        scan_data["updated_at"] = datetime.now().isoformat()

        save_result(scan_id, scan_data)

        print("\n========== RESULT SAVED ==========")

        print(json.dumps(scan_data, indent=4))

        return jsonify({

            "success": True,

            "scan_id": scan_id,

            "status": scan_data["status"]

        }), 200

    except Exception as error:

        traceback.print_exc()

        return jsonify({

            "success": False,

            "error": str(error)

        }), 500


# ==========================================
# 9. SCAN STATUS API
# ==========================================

@app.route("/scan-status/<scan_id>")
def scan_status(scan_id):

    result = get_result(scan_id)

    if result is None:

        return jsonify({

            "success": False,

            "message": "Scan not found"

        }), 404

    return jsonify(result)


# ==========================================
# 10. HISTORY
# ==========================================

@app.route("/history")
def history():

    documents = []

    for file in RESULTS_DIR.glob("*.json"):

        try:

            with open(file, "r", encoding="utf-8") as f:

                documents.append(json.load(f))

        except (OSError, json.JSONDecodeError):

            continue

    documents.sort(
        key=lambda item: item.get("created_at", ""),
        reverse=True
    )

    if (BASE_DIR / "templates" / "history.html").exists():

        return render_template(
            "history.html",
            documents=documents
        )

    flash("My Documents page is coming soon.")

    return redirect(url_for("dashboard"))


# ==========================================
# 11. OTHER WORKSPACE PAGES
# ==========================================

@app.route("/ai-detector")
def ai_detector():

    flash("AI Detector page is not created yet.")

    return redirect(url_for("dashboard"))


@app.route("/grammar")
def grammar():

    flash("Grammar Checker is available through Document Analysis.")

    return redirect(url_for("plagiarism"))


@app.route("/writing-assistant")
def writing_assistant():

    flash("Writing Assistant page is not created yet.")

    return redirect(url_for("dashboard"))


# ==========================================
# 12. TEST ROUTES
# ==========================================

@app.route("/test")
def test():

    return jsonify({

        "status": "running",

        "application": "WriteGuard"

    })


@app.route("/test-webhook")
def test_webhook():

    return jsonify({

        "status": "working",

        "message": "WriteGuard webhook endpoint is available"

    })


# ==========================================
# 13. ERROR HANDLERS
# ==========================================

@app.errorhandler(404)
def not_found(error):

    return jsonify({

        "error": "Page not found"

    }), 404


@app.errorhandler(413)
def file_too_large(error):

    flash("Maximum upload size is 10 MB.", "error")

    return redirect(url_for("plagiarism"))


# ==========================================
# 14. RUN APPLICATION
# ==========================================

if __name__ == "__main__":

    print("====================================")
    print("       WRITEGUARD STARTED")
    print("====================================")

    print("Dashboard:")
    print("http://127.0.0.1:5000/dashboard")

    print("Plagiarism Checker:")
    print("http://127.0.0.1:5000/plagiarism")

    print("Webhook:")
    print("/webhook/{STATUS}")

    print("====================================")

    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False
    )
