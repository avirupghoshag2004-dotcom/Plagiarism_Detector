
import uuid
import subprocess
import sys
import json
import re
import traceback

from pathlib import Path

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


# ==========================================
# 1. FLASK CONFIGURATION
# ==========================================

app = Flask(__name__)

BASE_DIR = Path(__file__).resolve().parent

UPLOAD_FOLDER = BASE_DIR / "documents"
SCAN_RESULTS_FOLDER = BASE_DIR / "scan_results"

SUBMIT_SCRIPT = BASE_DIR / "submit_test.py"

UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)
SCAN_RESULTS_FOLDER.mkdir(parents=True, exist_ok=True)

app.config["UPLOAD_FOLDER"] = str(UPLOAD_FOLDER)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

app.secret_key = "plagiarism-checker-secret-key"

ALLOWED_EXTENSIONS = {"txt", "pdf", "docx"}


# ==========================================
# 2. CHECK FILE EXTENSION
# ==========================================

def allowed_file(filename):

    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in ALLOWED_EXTENSIONS
    )


# ==========================================
# 3. HOME PAGE
# ==========================================

@app.route("/", methods=["GET"])
def home():

    return render_template("index.html")


# ==========================================
# 4. UPLOAD AND SUBMIT TO COPYLEAKS
# ==========================================

@app.route("/upload", methods=["POST"])
def upload_file():

    if "document" not in request.files:

        flash("Please select a document.")

        return redirect(url_for("home"))

    file = request.files["document"]

    if file.filename == "":

        flash("No file selected.")

        return redirect(url_for("home"))

    if not allowed_file(file.filename):

        flash("Only TXT, PDF and DOCX files are allowed.")

        return redirect(url_for("home"))

    original_filename = secure_filename(file.filename)

    if not original_filename:

        flash("Invalid filename.")

        return redirect(url_for("home"))

    extension = original_filename.rsplit(".", 1)[1].lower()

    unique_filename = (
        f"{uuid.uuid4().hex}.{extension}"
    )

    file_path = UPLOAD_FOLDER / unique_filename

    try:

        # Save uploaded document
        file.save(str(file_path))

        print("Document uploaded:", original_filename)

        # Check submission script
        if not SUBMIT_SCRIPT.exists():

            raise FileNotFoundError(
                "submit_test.py not found."
            )

        # Submit document to Copyleaks
        result = subprocess.run(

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

        output = result.stdout

        print("Copyleaks output:")
        print(output)

        if result.returncode != 0:

            print("Copyleaks error:")
            print(result.stderr)

            return render_template(

                "index.html",

                uploaded=True,

                filename=original_filename,

                submission_failed=True,

                error_message=(
                    result.stderr or output or
                    "Copyleaks submission failed."
                )
            )

        # Extract Scan ID
        match = re.search(
            r"Scan ID:\s*(\S+)",
            output
        )

        scan_id = match.group(1) if match else None

        return render_template(

            "index.html",

            uploaded=True,

            filename=original_filename,

            scan_submitted=True,

            scan_id=scan_id,

            scan_output=output

        )

    except subprocess.TimeoutExpired:

        return render_template(

            "index.html",

            uploaded=True,

            filename=original_filename,

            submission_failed=True,

            error_message="Copyleaks submission timed out."

        )

    except Exception as error:

        app.logger.exception(
            "Document upload or submission failed"
        )

        return render_template(

            "index.html",

            uploaded=True,

            filename=original_filename,

            submission_failed=True,

            error_message=str(error)

        )


# ==========================================
# 5. COPYLEAKS WEBHOOK RECEIVER
# ==========================================

@app.route("/webhook/<status>", methods=["POST"])
def copyleaks_webhook(status):

    try:

        data = request.get_json(silent=True)

        if not isinstance(data, dict):

            return jsonify({
                "error": "Invalid webhook JSON"
            }), 400

        # Extract Scan ID
        scanned_document = data.get(
            "scannedDocument", {}
        )

        scan_id = (
            scanned_document.get("scanId")
            or data.get("scanId")
        )

        if not scan_id:

            return jsonify({
                "error": "Scan ID missing"
            }), 400

        # Validate Scan ID
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", scan_id):

            return jsonify({
                "error": "Invalid Scan ID"
            }), 400

        print("\n================================")
        print("COPYLEAKS WEBHOOK RECEIVED")
        print("Status:", status)
        print("Scan ID:", scan_id)
        print("================================\n")

        # Save webhook data
        result_file = (
            SCAN_RESULTS_FOLDER /
            f"{scan_id}.json"
        )

        result_data = {

            "status": status,

            "scan_id": scan_id,

            "data": data

        }

        # Do not let a later non-completion event
        # overwrite an already completed result.
        if result_file.exists():

            with open(
                result_file,
                "r",
                encoding="utf-8"
            ) as existing_file:

                existing_data = json.load(existing_file)

            if (
                existing_data.get("status") == "completed"
                and status.lower() != "completed"
            ):

                return jsonify({
                    "message": "Completed result already saved"
                }), 200

        with open(
            result_file,
            "w",
            encoding="utf-8"
        ) as output_file:

            json.dump(
                result_data,
                output_file,
                indent=4
            )

        print("Webhook result saved successfully!")

        return jsonify({

            "message": "Webhook received successfully",

            "scan_id": scan_id,

            "status": status

        }), 200

    except Exception:

        app.logger.exception(
            "Webhook processing failed"
        )

        return jsonify({
            "error": "Webhook processing failed"
        }), 500


# ==========================================
# 6. CHECK SCAN STATUS AND RESULTS
# ==========================================

@app.route("/scan-status/<scan_id>", methods=["GET"])
def scan_status(scan_id):

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", scan_id):

        return jsonify({
            "error": "Invalid Scan ID"
        }), 400

    result_file = (
        SCAN_RESULTS_FOLDER /
        f"{scan_id}.json"
    )

    if not result_file.exists():

        return jsonify({

            "status": "processing",

            "scan_id": scan_id,

            "message": "Waiting for Copyleaks results."

        }), 200

    try:

        with open(
            result_file,
            "r",
            encoding="utf-8"
        ) as file:

            result = json.load(file)

        data = result.get("data", {})

        results = data.get("results", {})

        score = results.get("score", {})

        sources = []

        for category in [
            "internet",
            "database",
            "batch",
            "repositories"
        ]:

            for item in results.get(category, []):

                sources.append({

                    "category": category,

                    "title": item.get("title"),

                    "matched_words": item.get(
                        "matchedWords", 0
                    ),

                    "url": item.get("url")

                })

        return jsonify({

            "status": result.get("status"),

            "scan_id": scan_id,

            "total_words": data.get(
                "scannedDocument", {}
            ).get("totalWords"),

            "total_excluded": data.get(
                "scannedDocument", {}
            ).get("totalExcluded"),

            "plagiarism_percentage": score.get(
                "aggregatedScore"
            ),

            "identical_words": score.get(
                "identicalWords"
            ),

            "minor_changed_words": score.get(
                "minorChangedWords"
            ),

            "related_meaning_words": score.get(
                "relatedMeaningWords"
            ),

            "sources": sources,

            "raw_results": data

        }), 200

    except Exception:

        app.logger.exception(
            "Could not read scan results"
        )

        return jsonify({
            "error": "Could not read scan results"
        }), 500


# ==========================================
# 7. FILE SIZE ERROR
# ==========================================

@app.errorhandler(413)
def file_too_large(error):

    return jsonify({

        "error": "File too large. Maximum size is 10 MB."

    }), 413


# ==========================================
# 8. PAGE NOT FOUND
# ==========================================

@app.errorhandler(404)
def page_not_found(error):

    return "404 - Page Not Found", 404


# ==========================================
# 9. START FLASK SERVER
# ==========================================

if __name__ == "__main__":

    print("================================")
    print("PLAGIARISM CHECKER STARTED")
    print("================================")

    app.run(

        host="0.0.0.0",

        port=5000,

        debug=True

    )
