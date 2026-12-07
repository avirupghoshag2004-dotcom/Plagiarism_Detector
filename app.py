
import os
import re
import json
import uuid
import subprocess
import sys
import logging

from pathlib import Path
from datetime import datetime, timezone

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    jsonify,
    send_file
)

from werkzeug.utils import secure_filename
from dotenv import load_dotenv

from grammar_checker import check_grammar
from plagiarism_engine import run_free_plagiarism_check

from database import (
    save_document,
    create_scan,
    update_scan_by_uuid,
    get_all_scan_records,
    get_all_documents,
    get_document_by_id,
    get_scan_by_uuid,
    save_grammar_issues,
    get_grammar_issues,
    get_live_document,
    save_live_document,
    update_live_document,
    get_dashboard_statistics
)


# =====================================================
# CONFIGURATION
# =====================================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

app = Flask(__name__)

app.secret_key = (
    os.getenv("SECRET_KEY")
    or os.getenv("FLASK_SECRET_KEY")
    or "change-this-writeguard-secret"
)

MAX_UPLOAD_SIZE = int(
    os.getenv(
        "MAX_CONTENT_LENGTH",
        str(10 * 1024 * 1024)
    )
)

app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_SIZE

UPLOAD_FOLDER = BASE_DIR / "documents"
SCAN_FOLDER = BASE_DIR / "scan_results"
REPORT_FOLDER = BASE_DIR / "reports"

LIVE_FOLDER = UPLOAD_FOLDER / "live_editor"
CORRECTED_FOLDER = UPLOAD_FOLDER / "corrected"

for folder in (
    UPLOAD_FOLDER,
    SCAN_FOLDER,
    REPORT_FOLDER,
    LIVE_FOLDER,
    CORRECTED_FOLDER
):
    folder.mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = {
    "pdf",
    "txt",
    "docx"
}

ENABLE_FREE_WEB_SEARCH = (
    os.getenv("ENABLE_FREE_WEB_SEARCH", "true").lower()
    in ("true", "1", "yes", "on")
)

ENABLE_COPYLEAKS = (
    os.getenv("ENABLE_COPYLEAKS", "false").lower()
    in ("true", "1", "yes", "on")
)

ENABLE_COPYLEAKS_EXPORT = (
    os.getenv("ENABLE_COPYLEAKS_EXPORT", "false").lower()
    in ("true", "1", "yes", "on")
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)


# =====================================================
# BASIC HELPERS
# =====================================================

def allowed_file(filename):

    return (
        bool(filename)
        and "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def count_words(text):

    if not text:
        return 0

    return len(
        re.findall(r"\b[\w'-]+\b", text)
    )


def safe_number(value, default=None):

    try:

        number = float(value)

        if (
            number != number
            or number in (
                float("inf"),
                float("-inf")
            )
        ):
            return default

        return number

    except (ValueError, TypeError):

        return default


def valid_scan_id(scan_id):

    return (
        isinstance(scan_id, str)
        and bool(
            re.fullmatch(
                r"[a-zA-Z0-9_-]+",
                scan_id
            )
        )
    )


# =====================================================
# JSON RESULT STORAGE
# =====================================================

def save_result(scan_id, data):

    if not valid_scan_id(scan_id):
        raise ValueError("Invalid scan ID")

    if not isinstance(data, dict):
        raise ValueError("Result must be a dictionary")

    path = SCAN_FOLDER / f"{scan_id}.json"

    temporary = path.with_suffix(".json.tmp")

    with open(
        temporary,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=4,
            default=str
        )

    temporary.replace(path)

    return True


def get_result(scan_id):

    if not valid_scan_id(scan_id):
        return None

    path = SCAN_FOLDER / f"{scan_id}.json"

    if not path.is_file():
        return None

    try:

        with open(
            path,
            "r",
            encoding="utf-8"
        ) as file:

            data = json.load(file)

        return data if isinstance(data, dict) else None

    except Exception:

        app.logger.exception(
            "Could not read scan result"
        )

        return None


# =====================================================
# SECURITY HELPERS
# =====================================================

def safe_error_message(error):

    message = str(error)

    message = re.sub(
        r"(?i)(api[_ -]?key|password|secret|token)\s*[:=]\s*\S+",
        "[hidden]",
        message
    )

    return message[:500]


def safe_file_path(path):

    try:

        resolved = Path(path).resolve()

        roots = [
            UPLOAD_FOLDER.resolve(),
            LIVE_FOLDER.resolve(),
            CORRECTED_FOLDER.resolve()
        ]

        return any(
            resolved == root or root in resolved.parents
            for root in roots
        )

    except Exception:

        return False


def get_scan_key(record):

    return (
        record.get("scan_uuid")
        or record.get("scan_id")
        or record.get("id")
    )


# =====================================================
# DATABASE HELPERS
# =====================================================

def update_scan_record(
    scan_uuid,
    status=None,
    score=None,
    grammar_errors=None,
    writing_score=None
):

    try:

        return update_scan_by_uuid(
            scan_uuid,
            scan_status=status,
            plagiarism_score=score,
            grammar_errors=grammar_errors,
            writing_score=writing_score
        )

    except Exception:

        app.logger.exception(
            "Database scan update failed"
        )

        return False


# =====================================================
# TEXT EXTRACTION
# =====================================================

def extract_text(file_path):

    file_path = Path(file_path)

    extension = file_path.suffix.lower()

    try:

        if extension == ".txt":

            return file_path.read_text(
                encoding="utf-8",
                errors="replace"
            )

        if extension == ".pdf":

            from pypdf import PdfReader

            reader = PdfReader(str(file_path))

            if reader.is_encrypted:
                raise ValueError(
                    "Encrypted PDF is not supported."
                )

            return "\n".join(
                page.extract_text() or ""
                for page in reader.pages
            )

        if extension == ".docx":

            from docx import Document

            document = Document(str(file_path))

            parts = [
                paragraph.text
                for paragraph in document.paragraphs
            ]

            for table in document.tables:

                for row in table.rows:

                    for cell in row.cells:
                        parts.append(cell.text)

            return "\n".join(parts)

        return ""

    except Exception:

        app.logger.exception(
            "Text extraction failed"
        )

        raise


# =====================================================
# GRAMMAR CHECKER
# =====================================================

def run_grammar_check(text):

    if not text or not text.strip():

        return {
            "success": True,
            "service_available": True,
            "service_status": "available",
            "errors": [],
            "total_errors": 0
        }

    try:

        result = check_grammar(text)

        if isinstance(result, list):

            result = {
                "success": True,
                "errors": result,
                "total_errors": len(result)
            }

        if not isinstance(result, dict):
            raise ValueError(
                "Invalid grammar response"
            )

        errors = result.get("errors", [])

        if not isinstance(errors, list):
            errors = []

        result["errors"] = errors
        result["total_errors"] = len(errors)

        success = result.get("success", True)

        result["service_available"] = bool(success)

        result["service_status"] = (
            "available" if success else "unavailable"
        )

        return result

    except Exception:

        app.logger.exception(
            "Grammar check failed"
        )

        return {
            "success": False,
            "service_available": False,
            "service_status": "unavailable",
            "errors": [],
            "total_errors": 0,
            "message": "Grammar service is unavailable."
        }


# =====================================================
# FREE PLAGIARISM CHECK
# =====================================================

def run_writeguard_free_check(
    file_path,
    document_id
):

    try:

        result = run_free_plagiarism_check(
            file_path=str(file_path),
            current_document_id=document_id,
            enable_web_search=ENABLE_FREE_WEB_SEARCH
        )

        if not isinstance(result, dict):

            raise ValueError(
                "Invalid plagiarism response"
            )

        return result

    except Exception as error:

        app.logger.exception(
            "Free plagiarism check failed"
        )

        return {
            "success": False,
            "engine": "writeguard_free",
            "message": "Free plagiarism check is unavailable.",
            "error": safe_error_message(error),
            "plagiarism_score": None,
            "sources": [],
            "total_words": 0
        }


# =====================================================
# COPYLEAKS SUBMISSION
# =====================================================

def submit_to_copyleaks(
    file_path,
    scan_id
):

    if not ENABLE_COPYLEAKS:

        raise RuntimeError(
            "Copyleaks is disabled."
        )

    script_path = BASE_DIR / "submit_test.py"

    if not script_path.is_file():

        raise FileNotFoundError(
            "submit_test.py not found"
        )

    process = subprocess.run(
        [
            sys.executable,
            str(script_path),
            str(file_path),
            str(scan_id)
        ],
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
        timeout=180
    )

    if process.stdout:

        app.logger.info(
            "Copyleaks: %s",
            process.stdout
        )

    if process.returncode != 0:

        raise RuntimeError(
            process.stderr
            or process.stdout
            or "Copyleaks submission failed"
        )

    return process.stdout


# =====================================================
# DASHBOARD
# =====================================================

def get_dashboard_data():

    records = get_all_scan_records(limit=100) or []

    documents = get_all_documents(limit=10) or []

    statistics = get_dashboard_statistics() or {}

    completed = 0
    pending = 0

    for record in records:

        status = str(
            record.get("scan_status", "")
        ).lower()

        if status in (
            "completed",
            "success"
        ):
            completed += 1

        elif status in (
            "pending",
            "processing",
            "submitted"
        ):
            pending += 1

    return {
        "total_documents": statistics.get(
            "total_documents",
            len(documents)
        ),
        "total_scans": statistics.get(
            "total_scans",
            len(records)
        ),
        "completed_scans": statistics.get(
            "completed_scans",
            completed
        ),
        "pending_scans": pending,
        "total_grammar_issues": statistics.get(
            "total_grammar_issues",
            0
        ),
        "average_plagiarism_score": statistics.get(
            "average_plagiarism_score"
        ),
        "recent_documents": documents,
        "records": records
    }


# =====================================================
# MAIN NAVIGATION
# =====================================================

@app.route("/")
def index():

    return redirect(
        url_for("dashboard")
    )


@app.route("/dashboard")
def dashboard():

    try:

        return render_template(
            "dashboard.html",
            **get_dashboard_data()
        )

    except Exception:

        app.logger.exception(
            "Dashboard error"
        )

        return "Dashboard could not be loaded. Check terminal.", 500


@app.route("/plagiarism")
def plagiarism():

    return render_template("index.html")


# =====================================================
# UPLOAD
# =====================================================

@app.route("/upload", methods=["POST"])
def upload():

    if "file" not in request.files:

        flash(
            "Please select a file.",
            "error"
        )

        return redirect(
            url_for("plagiarism")
        )

    uploaded_file = request.files["file"]

    if not uploaded_file.filename:

        flash(
            "Please select a file.",
            "error"
        )

        return redirect(
            url_for("plagiarism")
        )

    if not allowed_file(uploaded_file.filename):

        flash(
            "Only PDF, DOCX and TXT files are supported.",
            "error"
        )

        return redirect(
            url_for("plagiarism")
        )

    original_filename = secure_filename(
        uploaded_file.filename
    )

    if not original_filename:

        flash(
            "Invalid filename.",
            "error"
        )

        return redirect(
            url_for("plagiarism")
        )

    unique_name = (
        f"{uuid.uuid4().hex}_{original_filename}"
    )

    file_path = UPLOAD_FOLDER / unique_name

    try:

        uploaded_file.save(str(file_path))

        text = extract_text(file_path)

        if not text.strip():

            file_path.unlink(missing_ok=True)

            flash(
                "Could not extract text. Scanned PDFs may require OCR.",
                "error"
            )

            return redirect(
                url_for("plagiarism")
            )

        total_words = count_words(text)

        # Grammar analysis

        grammar_result = run_grammar_check(text)

        grammar_errors = grammar_result.get(
            "errors",
            []
        )

        grammar_count = len(grammar_errors)

        # Save document

        document_id = save_document(
            filename=original_filename,
            file_path=str(file_path),
            total_words=total_words
        )

        if not document_id:

            raise RuntimeError(
                "Could not save document in database."
            )

        # Create scan

        scan_uuid = uuid.uuid4().hex

        db_scan_id = create_scan(
            document_id=document_id,
            scan_uuid=scan_uuid
        )

        if not db_scan_id:

            raise RuntimeError(
                "Could not create scan record."
            )

        save_grammar_issues(
            document_id,
            grammar_errors
        )

        # Initial result

        result_data = {

            "scan_id": scan_uuid,

            "document_id": document_id,

            "filename": original_filename,

            "file_path": str(file_path),

            "total_words": total_words,

            "grammar": grammar_result,

            "grammar_issues": grammar_errors,

            "grammar_errors": grammar_count,

            "grammar_service_status": grammar_result.get(
                "service_status",
                "unknown"
            ),

            # Official Copyleaks score only.
            "plagiarism_score": None,

            # Free engine score stored separately.
            "free_plagiarism_score": None,

            "status": "pending",

            "copyleaks_status": (
                "pending" if ENABLE_COPYLEAKS else "disabled"
            ),

            "free_plagiarism": None,

            "free_plagiarism_status": "pending",

            "sources": {
                "internet": [],
                "database": [],
                "batch": [],
                "repositories": [],
                "internalAIData": []
            },

            "created_at": datetime.now(
                timezone.utc
            ).isoformat()
        }

        save_result(
            scan_uuid,
            result_data
        )

        update_scan_record(
            scan_uuid,
            status="pending",
            grammar_errors=grammar_count
        )

        # Free plagiarism analysis

        free_result = run_writeguard_free_check(
            file_path,
            document_id
        )

        result_data["free_plagiarism"] = free_result

        result_data["free_plagiarism_status"] = (
            "completed"
            if free_result.get("success")
            else "unavailable"
        )

        result_data["free_plagiarism_score"] = (
            safe_number(
                free_result.get("plagiarism_score")
            )
            if free_result.get("success")
            else None
        )

        if free_result.get("success"):

            result_data["free_sources"] = (
                free_result.get("sources", [])
            )

        else:

            result_data["free_sources"] = []

        # Copyleaks submission

        if ENABLE_COPYLEAKS:

            try:

                submit_to_copyleaks(
                    file_path,
                    scan_uuid
                )

                result_data["copyleaks_status"] = "submitted"

                result_data["status"] = "pending"

            except Exception as error:

                app.logger.exception(
                    "Copyleaks submission failed"
                )

                result_data["copyleaks_status"] = "error"

                result_data["submission_error"] = (
                    safe_error_message(error)
                )

                result_data["status"] = (
                    "completed"
                    if free_result.get("success")
                    else "error"
                )

        else:

            result_data["copyleaks_status"] = "disabled"

            result_data["status"] = (
                "completed"
                if free_result.get("success")
                else "error"
            )

        save_result(
            scan_uuid,
            result_data
        )

        update_scan_record(
            scan_uuid,
            status=result_data["status"],
            grammar_errors=grammar_count
        )

        if not grammar_result.get("success"):

            flash(
                "Grammar service is unavailable.",
                "warning"
            )

        if not free_result.get("success"):

            flash(
                "Free plagiarism analysis is unavailable.",
                "warning"
            )

        return redirect(
            url_for(
                "report",
                scan_id=scan_uuid
            )
        )

    except Exception:

        app.logger.exception(
            "Upload failed"
        )

        file_path.unlink(missing_ok=True)

        flash(
            "Upload failed. Check the VS Code terminal.",
            "error"
        )

        return redirect(
            url_for("plagiarism")
        )


# =====================================================
# REPORT PAGE
# =====================================================

@app.route("/report/<scan_id>")
@app.route("/result/<scan_id>")
def report(scan_id):

    result = get_result(scan_id)

    if not result:

        record = get_scan_by_uuid(scan_id)

        if not record:
            return "Scan result not found.", 404

        return "Scan result file is missing.", 404

    grammar = result.get("grammar") or {}

    grammar_issues = grammar.get(
        "errors",
        result.get("grammar_issues", [])
    )

    return render_template(
        "result.html",
        result=result,
        scan_id=scan_id,
        filename=result.get("filename"),
        scan_status=result.get("status"),
        grammar_issues=grammar_issues
    )


# =====================================================
# COPYLEAKS WEBHOOK
# =====================================================

def process_webhook(status, scan_id=None):

    payload = request.get_json(silent=True) or {}

    if not isinstance(payload, dict):

        return jsonify({
            "success": False,
            "message": "Invalid webhook payload"
        }), 400

    if not scan_id:

        scanned = payload.get(
            "scannedDocument"
        ) or {}

        scan_id = (
            scanned.get("scanId")
            or payload.get("scanId")
            or payload.get("scan_id")
        )

    if not valid_scan_id(scan_id):

        return jsonify({
            "success": False,
            "message": "Invalid or missing Scan ID"
        }), 400

    result_data = get_result(scan_id)

    if not result_data:

        return jsonify({
            "success": False,
            "message": "Scan result not found"
        }), 404

    results_data = payload.get("results") or {}

    if not isinstance(results_data, dict):
        results_data = {}

    # Copyleaks completed webhook:
    # payload["results"]["score"]["aggregatedScore"]

    score_data = results_data.get("score") or {}

    if not isinstance(score_data, dict):
        score_data = {}

    score = score_data.get("aggregatedScore")

    if score is None:
        score = payload.get("plagiarismScore")

    score = safe_number(score)

    if score is not None and not 0 <= score <= 100:
        score = None

    error_data = payload.get("error")

    scanned_document = payload.get(
        "scannedDocument"
    ) or {}

    if not isinstance(scanned_document, dict):
        scanned_document = {}

    # Store total words from official webhook.

    total_words = scanned_document.get("totalWords")

    if total_words is not None:

        try:
            result_data["total_words"] = int(total_words)
        except (ValueError, TypeError):
            pass

    # Preserve Copyleaks source categories.

    copyleaks_sources = {}

    for category in (
        "internet",
        "database",
        "batch",
        "repositories",
        "internalAIData"
    ):

        category_data = results_data.get(
            category,
            []
        )

        copyleaks_sources[category] = (
            category_data
            if isinstance(category_data, list)
            else []
        )

    result_data["copyleaks_sources"] = copyleaks_sources

    result_data["score_details"] = score_data

    result_data["webhook_payload"] = payload

    result_data["webhook_received_at"] = datetime.now(
        timezone.utc
    ).isoformat()

    # Copyleaks may report an error through the URL status
    # or through the webhook payload.

    webhook_status = str(status).lower().strip()

    failed = (
        webhook_status in (
            "error",
            "failed",
            "failure"
        )
        or bool(error_data)
    )

    if failed:

        result_data["copyleaks_status"] = "error"

        result_data["copyleaks_error"] = (
            error_data
            or payload.get("message")
            or "Copyleaks scan failed."
        )

        free_result = (
            result_data.get("free_plagiarism") or {}
        )

        result_data["status"] = (
            "completed"
            if free_result.get("success")
            else "error"
        )

        update_scan_record(
            scan_id,
            status=result_data["status"],
            grammar_errors=result_data.get(
                "grammar_errors",
                0
            )
        )

    elif webhook_status == "completed":

        result_data["copyleaks_status"] = "completed"

        # Only official Copyleaks score is stored here.
        result_data["plagiarism_score"] = score

        result_data["status"] = "completed"

        update_scan_record(
            scan_id,
            status="completed",
            score=score,
            grammar_errors=result_data.get(
                "grammar_errors",
                0
            )
        )

    elif webhook_status in (
        "creditschecked",
        "indexed"
    ):

        result_data["copyleaks_status"] = webhook_status

    else:

        result_data["copyleaks_status"] = webhook_status

    save_result(
        scan_id,
        result_data
    )

    return jsonify({
        "success": True,
        "scan_id": scan_id,
        "status": result_data.get("status"),
        "copyleaks_status": result_data.get("copyleaks_status"),
        "plagiarism_score": result_data.get("plagiarism_score"),
        "free_plagiarism_score": result_data.get(
            "free_plagiarism_score"
        ),
        "message": "Webhook processed."
    }), 200


@app.route(
    "/webhook/<status>/<scan_id>",
    methods=["POST"]
)
def webhook_with_scan_id(status, scan_id):

    return process_webhook(
        status,
        scan_id
    )


@app.route(
    "/webhook/<status>",
    methods=["POST"]
)
def webhook_without_scan_id(status):

    return process_webhook(status)


# =====================================================
# SCAN STATUS
# =====================================================

@app.route("/scan-status/<scan_id>")
def scan_status(scan_id):

    result = get_result(scan_id)

    if not result:

        return jsonify({
            "success": False,
            "message": "Scan not found"
        }), 404

    grammar = result.get("grammar") or {}

    return jsonify({

        "success": True,

        "scan_id": scan_id,

        "status": result.get("status"),

        "plagiarism_score": result.get(
            "plagiarism_score"
        ),

        "free_plagiarism_score": result.get(
            "free_plagiarism_score"
        ),

        "grammar_errors": result.get(
            "grammar_errors",
            0
        ),

        "grammar_service_status": result.get(
            "grammar_service_status",
            "unknown"
        ),

        "grammar_success": grammar.get(
            "success",
            False
        ),

        "total_words": result.get(
            "total_words",
            0
        ),

        "sources": result.get(
            "copyleaks_sources",
            {}
        ),

        "free_sources": result.get(
            "free_sources",
            []
        ),

        "free_plagiarism_status": result.get(
            "free_plagiarism_status"
        ),

        "copyleaks_status": result.get(
            "copyleaks_status"
        )
    })


# =====================================================
# HISTORY
# =====================================================

@app.route("/history")
def history():

    try:

        records = get_all_scan_records(
            limit=100
        ) or []

        return render_template(
            "history.html",
            records=records,
            scans=records,
            history=records
        )

    except Exception:

        app.logger.exception(
            "History page failed"
        )

        return "Could not load scan history.", 500


# =====================================================
# DOCUMENTS
# =====================================================

@app.route("/documents")
def documents():

    try:

        all_documents = get_all_documents(
            limit=100
        ) or []

        return render_template(
            "documents.html",
            documents=all_documents
        )

    except Exception:

        app.logger.exception(
            "Documents page failed"
        )

        return "Could not load documents.", 500


@app.route("/documents/<int:document_id>")
def document_detail(document_id):

    document = get_document_by_id(document_id)

    if not document:
        return "Document not found.", 404

    return jsonify({
        "success": True,
        "document": document
    })


# =====================================================
# GRAMMAR CHECKER
# =====================================================

@app.route(
    "/grammar",
    methods=["GET", "POST"]
)
def grammar():

    if request.method == "GET":

        return render_template("grammar.html")

    data = request.get_json(silent=True) or {}

    text = data.get("text", "")

    if not isinstance(text, str):

        return jsonify({
            "success": False,
            "message": "Invalid text"
        }), 400

    if len(text) > 200000:

        return jsonify({
            "success": False,
            "message": "Text is too long"
        }), 413

    return jsonify(
        run_grammar_check(text)
    )


# =====================================================
# AI DETECTOR
# =====================================================

@app.route(
    "/ai-detector",
    methods=["GET", "POST"]
)
def ai_detector():

    if request.method == "GET":

        return render_template(
            "ai_detector.html"
        )

    data = request.get_json(silent=True) or {}

    text = data.get("text", "")

    if not isinstance(text, str) or not text.strip():

        return jsonify({
            "success": False,
            "available": False,
            "message": "Please enter text."
        }), 400

    return jsonify({
        "success": False,
        "available": False,
        "ai_percentage": None,
        "label": "Not Available",
        "message": "An AI detection service has not been configured."
    }), 503


# =====================================================
# WRITING ASSISTANT
# =====================================================

@app.route(
    "/writing-assistant",
    methods=["GET", "POST"]
)
def writing_assistant():

    if request.method == "GET":

        return render_template(
            "writing_assistant.html"
        )

    data = request.get_json(silent=True) or {}

    text = data.get("text", "")

    if not isinstance(text, str) or not text.strip():

        return jsonify({
            "success": False,
            "message": "Please enter text."
        }), 400

    return jsonify({
        "success": False,
        "available": False,
        "message": "Writing Assistant service is not configured yet."
    }), 503


# =====================================================
# LIVE WRITING EDITOR
# =====================================================

@app.route("/live-editor")
def live_editor():

    return render_template(
        "live_editor.html"
    )


@app.route(
    "/api/live-check",
    methods=["POST"]
)
def live_check():

    data = request.get_json(silent=True) or {}

    text = data.get("text", "")

    if not isinstance(text, str):

        return jsonify({
            "success": False,
            "message": "Invalid text"
        }), 400

    return jsonify(
        run_grammar_check(text)
    )


@app.route(
    "/api/live-save",
    methods=["POST"]
)
def live_save():

    data = request.get_json(silent=True) or {}

    try:

        document_id = data.get("document_id")

        filename = (
            data.get("filename")
            or data.get("title")
            or "Untitled.txt"
        )

        content = (
            data.get("content")
            if data.get("content") is not None
            else data.get("text", "")
        )

        filename = (
            secure_filename(str(filename))
            or "Untitled.txt"
        )

        if not filename.lower().endswith(".txt"):
            filename += ".txt"

        if not isinstance(content, str):

            return jsonify({
                "success": False,
                "message": "Invalid document content"
            }), 400

        if len(content) > 2_000_000:

            return jsonify({
                "success": False,
                "message": "Document is too large"
            }), 413

        if document_id:

            document_id = int(document_id)

            existing = get_live_document(
                document_id
            )

            if not existing:

                return jsonify({
                    "success": False,
                    "message": "Document not found"
                }), 404

            old_path = Path(
                existing["file_path"]
            ).resolve()

            if old_path.parent != LIVE_FOLDER.resolve():

                return jsonify({
                    "success": False,
                    "message": "Invalid document path"
                }), 403

            file_path = old_path

            file_path.write_text(
                content,
                encoding="utf-8"
            )

            success = update_live_document(
                document_id,
                filename,
                str(file_path),
                count_words(content)
            )

            if success is False:

                return jsonify({
                    "success": False,
                    "message": "Could not update document"
                }), 500

        else:

            unique_filename = (
                f"{uuid.uuid4().hex}_{filename}"
            )

            file_path = LIVE_FOLDER / unique_filename

            file_path.write_text(
                content,
                encoding="utf-8"
            )

            document_id = save_live_document(
                filename,
                str(file_path),
                count_words(content)
            )

            if not document_id:

                file_path.unlink(missing_ok=True)

                return jsonify({
                    "success": False,
                    "message": "Could not save document"
                }), 500

        return jsonify({

            "success": True,

            "document_id": document_id,

            "filename": filename,

            "title": filename,

            "content": content,

            "text": content,

            "total_words": count_words(content)
        })

    except Exception:

        app.logger.exception(
            "Live save failed"
        )

        return jsonify({
            "success": False,
            "message": "Could not save document"
        }), 500


@app.route(
    "/api/live-document/<int:document_id>"
)
def get_live_document_api(document_id):

    try:

        document = get_live_document(
            document_id
        )

        if not document:

            return jsonify({
                "success": False,
                "message": "Document not found"
            }), 404

        file_path = Path(
            document["file_path"]
        ).resolve()

        if file_path.parent != LIVE_FOLDER.resolve():

            return jsonify({
                "success": False,
                "message": "Invalid document path"
            }), 403

        if not file_path.is_file():

            return jsonify({
                "success": False,
                "message": "Document file not found"
            }), 404

        content = file_path.read_text(
            encoding="utf-8",
            errors="replace"
        )

        return jsonify({

            "success": True,

            "document_id": document["id"],

            "filename": document["filename"],

            "title": document["filename"],

            "content": content,

            "text": content,

            "total_words": document["total_words"]
        })

    except Exception:

        app.logger.exception(
            "Live document load failed"
        )

        return jsonify({
            "success": False,
            "message": "Could not load document"
        }), 500


# =====================================================
# ORIGINAL DOCUMENT CORRECTION API
# =====================================================

@app.route(
    "/api/correction-document/<scan_id>"
)
def correction_document(scan_id):

    result = get_result(scan_id)

    if not result:

        return jsonify({
            "success": False,
            "message": "Scan not found"
        }), 404

    original_path = Path(
        result.get("file_path", "")
    ).resolve()

    if (
        not safe_file_path(original_path)
        or not original_path.is_file()
    ):

        return jsonify({
            "success": False,
            "message": "Original document not found"
        }), 404

    text = extract_text(original_path)

    if not text.strip():

        return jsonify({
            "success": False,
            "message": "Could not extract document text"
        }), 400

    grammar_result = result.get("grammar")

    if not isinstance(grammar_result, dict):

        grammar_result = run_grammar_check(text)

    return jsonify({

        "success": True,

        "scan_id": scan_id,

        "filename": result.get("filename"),

        "content": text,

        "grammar": grammar_result,

        "errors": grammar_result.get("errors", []),

        "total_errors": grammar_result.get(
            "total_errors",
            0
        ),

        "grammar_service_status": grammar_result.get(
            "service_status",
            "unknown"
        )
    })


# =====================================================
# CREATE CORRECTED FILE
# =====================================================

def create_corrected_file(
    original_path,
    corrected_text,
    scan_id
):

    original_path = Path(original_path)

    extension = original_path.suffix.lower()

    stem = (
        secure_filename(original_path.stem)
        or "document"
    )

    suffix = uuid.uuid4().hex[:8]

    if extension == ".txt":

        output = (
            CORRECTED_FOLDER
            / f"{stem}_corrected_{suffix}.txt"
        )

        output.write_text(
            corrected_text,
            encoding="utf-8"
        )

        return output

    if extension == ".docx":

        from docx import Document

        output = (
            CORRECTED_FOLDER
            / f"{stem}_corrected_{suffix}.docx"
        )

        document = Document()

        for paragraph in corrected_text.splitlines():

            document.add_paragraph(paragraph)

        document.save(str(output))

        return output

    if extension == ".pdf":

        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import (
            SimpleDocTemplate,
            Paragraph,
            Spacer
        )
        from reportlab.lib.units import mm
        from xml.sax.saxutils import escape

        output = (
            CORRECTED_FOLDER
            / f"{stem}_corrected_{suffix}.pdf"
        )

        pdf = SimpleDocTemplate(
            str(output),
            pagesize=A4,
            rightMargin=20 * mm,
            leftMargin=20 * mm,
            topMargin=20 * mm,
            bottomMargin=20 * mm
        )

        styles = getSampleStyleSheet()

        story = []

        for paragraph in corrected_text.splitlines():

            if paragraph.strip():

                story.append(
                    Paragraph(
                        escape(paragraph),
                        styles["Normal"]
                    )
                )

                story.append(
                    Spacer(1, 5)
                )

            else:

                story.append(
                    Spacer(1, 8)
                )

        pdf.build(story)

        return output

    raise ValueError(
        "Unsupported document format"
    )


@app.route(
    "/api/correct-document/<scan_id>",
    methods=["POST"]
)
def save_document_corrections(scan_id):

    result = get_result(scan_id)

    if not result:

        return jsonify({
            "success": False,
            "message": "Scan not found"
        }), 404

    data = request.get_json(silent=True) or {}

    corrected_text = data.get("content")

    if not isinstance(corrected_text, str):

        return jsonify({
            "success": False,
            "message": "Corrected text is required"
        }), 400

    if len(corrected_text) > 2_000_000:

        return jsonify({
            "success": False,
            "message": "Corrected text is too large"
        }), 413

    original_path = Path(
        result.get("file_path", "")
    ).resolve()

    if (
        not safe_file_path(original_path)
        or not original_path.is_file()
    ):

        return jsonify({
            "success": False,
            "message": "Original document not found"
        }), 404

    try:

        corrected_path = create_corrected_file(
            original_path,
            corrected_text,
            scan_id
        )

        new_grammar = run_grammar_check(
            corrected_text
        )

        result["corrected_file_path"] = str(
            corrected_path
        )

        result["corrected_filename"] = (
            corrected_path.name
        )

        result["corrected_at"] = (
            datetime.now(timezone.utc).isoformat()
        )

        result["correction_saved"] = True

        result["corrected_grammar"] = new_grammar

        save_result(
            scan_id,
            result
        )

        return jsonify({

            "success": True,

            "message": "Corrected document saved",

            "corrected_filename": corrected_path.name,

            "download_url": url_for(
                "download_corrected",
                scan_id=scan_id
            ),

            "remaining_errors": new_grammar.get(
                "total_errors",
                0
            ),

            "grammar_service_status": new_grammar.get(
                "service_status",
                "unknown"
            )
        })

    except Exception:

        app.logger.exception(
            "Correction save failed"
        )

        return jsonify({
            "success": False,
            "message": "Could not save corrected document"
        }), 500


@app.route(
    "/download/corrected/<scan_id>",
    endpoint="download_corrected"
)
def download_corrected_document(scan_id):

    result = get_result(scan_id)

    if not result:
        return "Scan not found.", 404

    corrected_path = result.get(
        "corrected_file_path"
    )

    if not corrected_path:
        return "No corrected document available.", 404

    corrected_path = Path(
        corrected_path
    ).resolve()

    if corrected_path.parent != CORRECTED_FOLDER.resolve():

        return "Invalid corrected file path.", 403

    if not corrected_path.is_file():

        return "Corrected document not found.", 404

    return send_file(
        corrected_path,
        as_attachment=True,
        download_name=corrected_path.name
    )


# =====================================================
# COMBINED PDF REPORT
# =====================================================

@app.route(
    "/download/annotated/<scan_id>",
    endpoint="download_annotated"
)
def download_annotated_pdf(scan_id):

    result = get_result(scan_id)

    if not result:
        return "Scan result not found.", 404

    try:

        from pdf_annotator import create_annotated_report

        original_path = Path(
            result.get("file_path", "")
        ).resolve()

        if (
            not safe_file_path(original_path)
            or not original_path.is_file()
        ):

            return "Original document not found.", 404

        if original_path.suffix.lower() != ".pdf":

            return (
                "Combined PDF report is currently available only for PDF uploads.",
                400
            )

        grammar = result.get("grammar") or {}

        errors = grammar.get(
            "errors",
            []
        )

        copyleaks_sources = result.get(
            "copyleaks_sources",
            {}
        )

        all_sources = []

        if isinstance(copyleaks_sources, dict):

            for source_type, source_list in copyleaks_sources.items():

                if isinstance(source_list, list):

                    for source in source_list:

                        if isinstance(source, dict):

                            item = dict(source)

                            item.setdefault(
                                "source_type",
                                source_type
                            )

                            all_sources.append(item)

        free_result = result.get(
            "free_plagiarism"
        ) or {}

        output_path = (
            REPORT_FOLDER
            / f"WriteGuard_Complete_Report_{scan_id}.pdf"
        )

        plagiarism_data = {

            "status": result.get("status"),

            "plagiarism_score": result.get(
                "plagiarism_score"
            ),

            "free_plagiarism_score": result.get(
                "free_plagiarism_score"
            ),

            "score_details": result.get(
                "score_details",
                {}
            ),

            "sources": all_sources,

            "free_plagiarism": free_result,

            "total_words": result.get(
                "total_words",
                0
            )
        }

        report_info = create_annotated_report(
            input_pdf=original_path,
            output_pdf=output_path,
            errors=errors if isinstance(errors, list) else [],
            plagiarism=plagiarism_data
        )

        if not isinstance(report_info, dict):

            return "PDF annotator returned an invalid result.", 500

        if not report_info.get("success"):

            app.logger.error(
                "PDF report generation failed: %s",
                report_info.get("error")
            )

            return "Complete PDF report could not be generated.", 500

        if not output_path.is_file():

            return "Generated PDF file not found.", 500

        return send_file(
            output_path,
            as_attachment=True,
            download_name=output_path.name,
            mimetype="application/pdf"
        )

    except Exception:

        app.logger.exception(
            "Annotated PDF generation failed"
        )

        return (
            "Could not generate annotated PDF. Check terminal.",
            500
        )


# =====================================================
# DETAILED PDF REPORT
# =====================================================

@app.route(
    "/download/report/<scan_id>",
    endpoint="download_report"
)
def download_detailed_report(scan_id):

    result = get_result(scan_id)

    if not result:
        return "Scan result not found.", 404

    try:

        from pdf_report import create_detailed_report

        report_data = dict(result)

        report_data["grammar_issues"] = (
            result.get("grammar", {}).get(
                "errors",
                result.get("grammar_issues", [])
            )
        )

        report_data["plagiarism_score"] = (
            result.get("plagiarism_score")
        )

        report_data["free_plagiarism_score"] = (
            result.get("free_plagiarism_score")
        )

        output_path = create_detailed_report(
            report_data
        )

        if not output_path:

            return "Detailed report could not be created.", 500

        output_path = Path(
            output_path
        ).resolve()

        if not output_path.is_file():

            return "Detailed report file not found.", 500

        return send_file(
            output_path,
            as_attachment=True,
            download_name=output_path.name,
            mimetype="application/pdf"
        )

    except Exception:

        app.logger.exception(
            "Detailed PDF report failed"
        )

        return (
            "Could not generate detailed report. Check terminal.",
            500
        )


# =====================================================
# HEALTH CHECK
# =====================================================

@app.route("/health")
def health():

    return jsonify({

        "status": "ok",

        "application": "WriteGuard",

        "time": datetime.now(
            timezone.utc
        ).isoformat(),

        "copyleaks_enabled": ENABLE_COPYLEAKS,

        "copyleaks_export_enabled": ENABLE_COPYLEAKS_EXPORT,

        "free_web_search_enabled": ENABLE_FREE_WEB_SEARCH
    })


# =====================================================
# ERROR HANDLERS
# =====================================================

@app.errorhandler(413)
def file_too_large(error):

    return (
        "File is too large. Maximum size is 10 MB.",
        413
    )


@app.errorhandler(404)
def page_not_found(error):

    return "Page not found.", 404


@app.errorhandler(500)
def internal_server_error(error):

    app.logger.exception(
        "Internal server error"
    )

    return (
        "Internal Server Error. Check the VS Code terminal.",
        500
    )


# =====================================================
# RUN APPLICATION
# =====================================================

if __name__ == "__main__":

    print("=" * 55)
    print("             WRITEGUARD STARTED")
    print("=" * 55)

    print("Dashboard: http://127.0.0.1:5000/dashboard")
    print("Plagiarism: http://127.0.0.1:5000/plagiarism")
    print("Live Editor: http://127.0.0.1:5000/live-editor")
    print("Health: http://127.0.0.1:5000/health")

    print("=" * 55)

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False
    )
