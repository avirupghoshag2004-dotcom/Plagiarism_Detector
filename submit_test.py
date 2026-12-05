
import os
import sys
import base64
import traceback

from pathlib import Path
from dotenv import load_dotenv

from copyleaks.copyleaks import Copyleaks
from copyleaks.models.submit.document import FileDocument
from copyleaks.models.submit.properties.scan_properties import ScanProperties


# ==========================================
# CONFIGURATION
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

EMAIL = os.getenv("COPYLEAKS_EMAIL", "").strip()
API_KEY = os.getenv("COPYLEAKS_API_KEY", "").strip()

WEBHOOK_BASE_URL = os.getenv(
    "COPYLEAKS_WEBHOOK_BASE_URL", ""
).strip().rstrip("/")

SANDBOX = os.getenv(
    "COPYLEAKS_SANDBOX", "false"
).strip().lower() in ("true", "1", "yes")


# ==========================================
# MAIN SUBMISSION FUNCTION
# ==========================================

def submit_document(file_path, scan_id):

    file_path = Path(file_path)

    if not file_path.exists():
        raise FileNotFoundError(
            f"Document not found: {file_path}"
        )

    if file_path.suffix.lower() not in (
        ".txt", ".pdf", ".docx"
    ):
        raise ValueError(
            "Only TXT, PDF and DOCX files are supported."
        )

    if not EMAIL or not API_KEY:
        raise ValueError(
            "Copyleaks credentials are missing in .env"
        )

    if not WEBHOOK_BASE_URL:
        raise ValueError(
            "COPYLEAKS_WEBHOOK_BASE_URL is missing in .env"
        )

    if not WEBHOOK_BASE_URL.startswith("https://"):
        raise ValueError(
            "Webhook URL must use HTTPS."
        )

    # ======================================
    # READ AND ENCODE DOCUMENT
    # ======================================

    with open(file_path, "rb") as file:
        file_content = file.read()

    encoded_content = base64.b64encode(
        file_content
    ).decode("utf-8")

    # ======================================
    # LOGIN TO COPYLEAKS
    # ======================================

    auth_token = Copyleaks.login(
        EMAIL,
        API_KEY
    )

    # ======================================
    # WEBHOOK CONFIGURATION
    # ======================================

    webhook_url = (
        f"{WEBHOOK_BASE_URL}"
        f"/webhook/{{STATUS}}/{scan_id}"
    )

    scan_properties = ScanProperties(
        webhook_url
    )

    scan_properties.set_sandbox(SANDBOX)

    # ======================================
    # DOCUMENT SUBMISSION
    # ======================================

    file_submission = FileDocument(
        encoded_content,
        file_path.name
    )

    file_submission.set_properties(
        scan_properties
    )

    Copyleaks.submit_file(
        auth_token,
        scan_id,
        file_submission
    )

    print(f"Scan ID: {scan_id}")
    print(f"Filename: {file_path.name}")
    print("Submission: Successful")
    print(f"Sandbox: {SANDBOX}")


# ==========================================
# SCRIPT ENTRY POINT
# ==========================================

if __name__ == "__main__":

    try:

        if len(sys.argv) < 3:
            raise ValueError(
                "Usage: python submit_test.py <file_path> <scan_id>"
            )

        document_path = sys.argv[1]
        scan_id = sys.argv[2]

        submit_document(
            document_path,
            scan_id
        )

    except Exception as error:

        print(
            f"Copyleaks submission failed: {error}",
            file=sys.stderr
        )

        traceback.print_exc(file=sys.stderr)

        sys.exit(1)
