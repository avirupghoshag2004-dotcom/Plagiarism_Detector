from flask import render_template
from werkzeug.utils import secure_filename
import os

from flask import Flask, request, jsonify
import json
from pathlib import Path

app = Flask(__name__)

UPLOAD_FOLDER = "uploads"

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

ALLOWED_EXTENSIONS = {"txt", "pdf", "docx"}


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/upload", methods=["POST"])
def upload_file():

    if "document" not in request.files:
        return "No file selected"

    file = request.files["document"]

    if file.filename == "":
        return "No file selected"

    filename = secure_filename(file.filename)

    extension = filename.rsplit(".", 1)[-1].lower()

    if extension not in ALLOWED_EXTENSIONS:
        return "Only TXT, PDF and DOCX files are allowed"

    filepath = os.path.join(
        app.config["UPLOAD_FOLDER"], filename
    )

    file.save(filepath)

    return f"Document uploaded successfully: {filename}"

def home():
    return """
    <h1>Plagiarism Detection System</h1>
    <p>Welcome to our plagiarism checker.</p>
    <h3>Upload your document to check plagiarism.</h3>
    """
BASE_DIR = Path(__file__).resolve().parent
REPORT_FILE = BASE_DIR / "latest_report.json"


@app.route("/webhook", methods=["POST"])
def receive_report():

    data = request.get_json(silent=True)

    if not data:
        return jsonify({"error": "Invalid JSON"}), 400

    # Save Copyleaks report
    with open(REPORT_FILE, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4)

    print("Copyleaks report received!")

    return jsonify({
        "message": "Report received successfully"
    }), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
