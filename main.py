import os
from pathlib import Path

from flask import Flask, render_template, request
from werkzeug.utils import secure_filename

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from PyPDF2 import PdfReader
from docx import Document


app = Flask(__name__)

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_FOLDER = BASE_DIR / "uploads"
DOCUMENT_FOLDER = BASE_DIR / "documents"

ALLOWED_EXTENSIONS = {"txt", "pdf", "docx"}

app.config["UPLOAD_FOLDER"] = str(UPLOAD_FOLDER)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

UPLOAD_FOLDER.mkdir(exist_ok=True)
DOCUMENT_FOLDER.mkdir(exist_ok=True)


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def read_file(filepath):
    filepath = Path(filepath)
    extension = filepath.suffix.lower()

    if extension == ".txt":
        return filepath.read_text(encoding="utf-8", errors="ignore")

    elif extension == ".pdf":
        reader = PdfReader(str(filepath))
        return "\n".join(
            page.extract_text() or "" for page in reader.pages
        )

    elif extension == ".docx":
        document = Document(str(filepath))
        return "\n".join(
            paragraph.text for paragraph in document.paragraphs
        )

    raise ValueError("Unsupported file format")


def check_plagiarism(uploaded_text, reference_text):
    vectorizer = TfidfVectorizer()
    vectors = vectorizer.fit_transform(
        [uploaded_text, reference_text]
    )

    similarity = cosine_similarity(vectors[0], vectors[1])[0][0]

    percentage = similarity * 100

    return round(percentage, 2)


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/upload", methods=["GET", "POST"])
def upload_file():

    if request.method == "GET":
        return render_template("upload.html")

    if "file" not in request.files:
        return render_template(
            "upload.html",
            error="Please select a document."
        )

    file = request.files["file"]

    if file.filename == "":
        return render_template(
            "upload.html",
            error="No document selected."
        )

    if not allowed_file(file.filename):
        return render_template(
            "upload.html",
            error="Upload TXT, PDF or DOCX files only."
        )

    filename = secure_filename(file.filename)
    filepath = UPLOAD_FOLDER / filename

    file.save(filepath)

    try:
        uploaded_text = read_file(filepath)

        if not uploaded_text.strip():
            raise ValueError("The uploaded document is empty.")

        reference_files = [
            path for path in DOCUMENT_FOLDER.iterdir()
            if path.is_file()
            and path.suffix.lower() in {
                ".txt", ".pdf", ".docx"
            }
        ]

        if not reference_files:
            return render_template(
                "upload.html",
                filename=filename,
                error="No reference documents found in documents folder."
            )

        results = []

        for reference_file in reference_files:
            reference_text = read_file(reference_file)

            if not reference_text.strip():
                continue

            percentage = check_plagiarism(
                uploaded_text,
                reference_text
            )

            results.append({
                "filename": reference_file.name,
                "similarity": percentage,
                "originality": round(100 - percentage, 2)
            })

        if not results:
            raise ValueError("No readable reference documents found.")

        results.sort(
            key=lambda item: item["similarity"],
            reverse=True
        )

        return render_template(
            "upload.html",
            filename=filename,
            results=results
        )

    except Exception as error:
        return render_template(
            "upload.html",
            filename=filename,
            error=str(error)
        )


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False
    )