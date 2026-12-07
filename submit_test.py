
import os
import sys
import json
import uuid
import base64
import logging
import argparse

from pathlib import Path
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv


# =====================================================
# CONFIGURATION
# =====================================================

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

logger = logging.getLogger("WriteGuard-Copyleaks")

EMAIL = os.getenv("COPYLEAKS_EMAIL", "").strip()
API_KEY = os.getenv("COPYLEAKS_API_KEY", "").strip()

WEBHOOK_BASE_URL = (
    os.getenv("COPYLEAKS_WEBHOOK_BASE_URL")
    or os.getenv("WEBHOOK_BASE_URL")
    or ""
).strip().rstrip("/")

SANDBOX = (
    os.getenv("COPYLEAKS_SANDBOX", "false").lower()
    in ("true", "1", "yes", "on")
)

MAX_FILE_SIZE = 10 * 1024 * 1024

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".txt",
    ".docx"
}

AUTH_URL = (
    "https://id.copyleaks.com/v3/account/login/api"
)

API_BASE_URL = (
    "https://api.copyleaks.com/v3"
)

REQUEST_TIMEOUT = 60


# =====================================================
# VALIDATION
# =====================================================

def validate_configuration():

    missing = []

    if not EMAIL:
        missing.append("COPYLEAKS_EMAIL")

    if not API_KEY:
        missing.append("COPYLEAKS_API_KEY")

    if not WEBHOOK_BASE_URL:
        missing.append("COPYLEAKS_WEBHOOK_BASE_URL")

    if missing:
        raise ValueError(
            "Missing environment variables: "
            + ", ".join(missing)
        )

    if not WEBHOOK_BASE_URL.startswith("https://"):
        raise ValueError(
            "Webhook URL must use HTTPS."
        )


def validate_file(file_path):

    path = Path(file_path).resolve()

    if not path.is_file():
        raise FileNotFoundError(
            f"Document not found: {path}"
        )

    if path.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError(
            "Only PDF, TXT and DOCX are supported."
        )

    if path.stat().st_size <= 0:
        raise ValueError("Document is empty.")

    if path.stat().st_size > MAX_FILE_SIZE:
        raise ValueError(
            "Maximum upload size is 10 MB."
        )

    if len(path.name) > 255:
        raise ValueError(
            "Filename must not exceed 255 characters."
        )

    return path


def safe_error(response):

    try:
        return json.dumps(
            response.json(),
            ensure_ascii=False
        )[:1000]

    except Exception:
        return response.text[:1000]


# =====================================================
# AUTHENTICATION
# =====================================================

def get_access_token():

    validate_configuration()

    response = requests.post(
        AUTH_URL,
        json={
            "email": EMAIL,
            "key": API_KEY
        },
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json"
        },
        timeout=REQUEST_TIMEOUT
    )

    if not response.ok:
        raise RuntimeError(
            "Copyleaks authentication failed: "
            + safe_error(response)
        )

    data = response.json()

    token = (
        data.get("access_token")
        or data.get("accessToken")
    )

    if not token:
        raise RuntimeError(
            "Access token missing from response."
        )

    return token


# =====================================================
# WEBHOOK
# =====================================================

def build_webhook_url(scan_id):

    validate_configuration()

    # Copyleaks replaces {STATUS} with completed/error/etc.
    return (
        f"{WEBHOOK_BASE_URL}"
        f"/webhook/{{STATUS}}/{scan_id}"
    )


# =====================================================
# DOCUMENT SUBMISSION
# =====================================================

def submit_document(file_path, scan_id=None):

    path = validate_file(file_path)

    if not scan_id:
        scan_id = uuid.uuid4().hex

    if not isinstance(scan_id, str) or not scan_id:
        raise ValueError("Invalid scan ID.")

    token = get_access_token()

    with open(path, "rb") as file:
        encoded_document = base64.b64encode(
            file.read()
        ).decode("ascii")

    webhook_url = build_webhook_url(scan_id)

    payload = {
        "base64": encoded_document,
        "filename": path.name,
        "properties": {
            "sandbox": SANDBOX,
            "webhooks": {
                "status": webhook_url
            }
        }
    }

    # Correct official Copyleaks file submission endpoint.
    submit_url = (
        f"{API_BASE_URL}/scans/submit/file/{scan_id}"
    )

    response = requests.put(
        submit_url,
        json=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json"
        },
        timeout=REQUEST_TIMEOUT
    )

    if not response.ok:
        raise RuntimeError(
            "Copyleaks submission failed: "
            + safe_error(response)
        )

    try:
        response_data = response.json()
    except ValueError:
        response_data = {
            "message": response.text[:500]
        }

    return {
        "success": True,
        "scan_id": scan_id,
        "filename": path.name,
        "webhook_url": webhook_url,
        "sandbox": SANDBOX,
        "submitted_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "response": response_data
    }


# =====================================================
# COMMAND LINE
# =====================================================

def main():

    parser = argparse.ArgumentParser(
        description="WriteGuard Copyleaks Submission"
    )

    parser.add_argument(
        "file_path",
        help="PDF, TXT or DOCX file path"
    )

    parser.add_argument(
        "scan_id",
        nargs="?",
        default=None
    )

    args = parser.parse_args()

    try:

        result = submit_document(
            args.file_path,
            args.scan_id
        )

        print(json.dumps(
            result,
            indent=4,
            ensure_ascii=False
        ))

        return 0

    except Exception as error:

        logger.exception(
            "Copyleaks submission failed"
        )

        print(json.dumps({
            "success": False,
            "error": str(error)
        }, indent=4, ensure_ascii=False))

        return 1


if __name__ == "__main__":
    sys.exit(main())
