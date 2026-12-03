import traceback
import os
import base64
import uuid

from pathlib import Path
from dotenv import load_dotenv

from copyleaks.copyleaks import Copyleaks
from copyleaks.models.submit.document import FileDocument
from copyleaks.models.submit.properties.scan_properties import ScanProperties

load_dotenv()

EMAIL = os.getenv("COPYLEAKS_EMAIL")
API_KEY = os.getenv("COPYLEAKS_API_KEY")

WEBHOOK_URL = "https://webhook.site/b7b0f149-a5bd-44fd-a6e9-543e96f58cd5/{STATUS}"

BASE_DIR = Path(__file__).resolve().parent
FILE_PATH = BASE_DIR / "documents" / "sample.txt"

try:
    print("Connecting to Copyleaks...")

    auth_token = Copyleaks.login(EMAIL, API_KEY)

    print("Login successful!")

    with open(FILE_PATH, "rb") as file:
        file_content = file.read()

    base64_content = base64.b64encode(
        file_content
    ).decode("utf-8")

    scan_id = uuid.uuid4().hex

    scan_properties = ScanProperties(WEBHOOK_URL)
    scan_properties.set_sandbox(True)

    file_submission = FileDocument(
        base64_content,
        FILE_PATH.name
    )

    file_submission.set_properties(scan_properties)

    print("Submitting document...")

    Copyleaks.submit_file(
        auth_token,
        scan_id,
        file_submission
    )

    print("Document submitted successfully!")
    print("Scan ID:", scan_id)

except Exception as error:
    print("Error type:", type(error).__name__)
    print("Error details:", repr(error))
    traceback.print_exc()