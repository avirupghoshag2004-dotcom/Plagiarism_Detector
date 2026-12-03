
import os
import sys
import base64
import uuid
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

EMAIL = os.getenv("COPYLEAKS_EMAIL")
API_KEY = os.getenv("COPYLEAKS_API_KEY")

WEBHOOK_URL = (
    "https://ignition-shone-preorder.ngrok-free.dev"
    "/webhook/{STATUS}"
)


# ==========================================
# MAIN SUBMISSION FUNCTION
# ==========================================

def main():

    if len(sys.argv) < 2:
        raise ValueError("Please provide a document path.")

    file_path = Path(sys.argv[1]).resolve()

    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    if file_path.suffix.lower() not in [".txt", ".pdf", ".docx"]:
        raise ValueError("Only TXT, PDF and DOCX files are allowed.")

    if not EMAIL or not API_KEY:
        raise ValueError(
            "Copyleaks credentials missing. Check your .env file."
        )

    print("Connecting to Copyleaks...")

    # Login
    auth_token = Copyleaks.login(EMAIL, API_KEY)

    print("Login successful!")

    # Read uploaded file
    with open(file_path, "rb") as file:
        file_content = file.read()

    # Convert file to Base64
    base64_content = base64.b64encode(
        file_content
    ).decode("utf-8")

    # Create unique Scan ID
    scan_id = uuid.uuid4().hex

    # Configure webhook
    scan_properties = ScanProperties(WEBHOOK_URL)

    # Sandbox mode for testing
    scan_properties.set_sandbox(True)

    # Prepare document
    file_submission = FileDocument(
        base64_content,
        file_path.name
    )

    file_submission.set_properties(scan_properties)

    print("Submitting document...")

    # Submit to Copyleaks
    Copyleaks.submit_file(
        auth_token,
        scan_id,
        file_submission
    )

    print("Document submitted successfully!")
    print("Scan ID:", scan_id)
    print("File:", file_path.name)
    print("Webhook URL:", WEBHOOK_URL)


# ==========================================
# RUN
# ==========================================

if __name__ == "__main__":

    try:
        main()

    except Exception as error:
        print("Submission failed!", file=sys.stderr)
        print("Error:", str(error), file=sys.stderr)
        traceback.print_exc()
        sys.exit(1)
