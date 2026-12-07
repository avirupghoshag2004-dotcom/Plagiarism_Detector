
import os
import json
import logging
import re
import requests

from pathlib import Path
from datetime import datetime, timezone
from dotenv import load_dotenv


# ============================================================
# CONFIGURATION
# ============================================================

load_dotenv()

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent

EXPORT_DIR = BASE_DIR / "scan_results" / "exports"

EXPORT_DIR.mkdir(
    parents=True,
    exist_ok=True
)

COPYLEAKS_API_BASE = (
    "https://api.copyleaks.com/v3"
)

COPYLEAKS_EMAIL = os.getenv(
    "COPYLEAKS_EMAIL",
    ""
)

COPYLEAKS_API_KEY = os.getenv(
    "COPYLEAKS_API_KEY",
    ""
)

WEBHOOK_BASE_URL = (
    os.getenv("COPYLEAKS_WEBHOOK_BASE_URL")
    or os.getenv("WEBHOOK_BASE_URL")
    or ""
).rstrip("/")

REQUEST_TIMEOUT = 30


# ============================================================
# SAFE HELPERS
# ============================================================

def safe_string(value, default=""):
    if value is None:
        return default

    try:
        return str(value)
    except Exception:
        return default


def safe_dict(value):
    return value if isinstance(value, dict) else {}


def safe_list(value):
    return value if isinstance(value, list) else []


def safe_id(value):
    value = safe_string(value)

    cleaned = re.sub(
        r"[^a-zA-Z0-9_-]",
        "",
        value
    )

    if not cleaned:
        raise ValueError("Invalid ID")

    return cleaned


def utc_now():
    return datetime.now(
        timezone.utc
    ).isoformat()


def save_json(export_id, data):
    export_id = safe_id(export_id)

    path = EXPORT_DIR / f"{export_id}.json"

    temporary = EXPORT_DIR / f"{export_id}.tmp"

    with open(
        temporary,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            data,
            file,
            indent=4,
            ensure_ascii=False,
            default=str
        )

    os.replace(
        temporary,
        path
    )

    return str(path)


def load_json(export_id):
    export_id = safe_id(export_id)

    path = EXPORT_DIR / f"{export_id}.json"

    if not path.exists():
        return None

    try:

        with open(
            path,
            "r",
            encoding="utf-8"
        ) as file:

            data = json.load(file)

        return data if isinstance(data, dict) else None

    except (OSError, json.JSONDecodeError):
        logger.exception(
            "Could not load export data"
        )

        return None


# ============================================================
# AUTHENTICATION
# ============================================================

def get_access_token():
    """
    Authenticates with Copyleaks API.

    Uses the account login endpoint.
    """

    if not COPYLEAKS_EMAIL or not COPYLEAKS_API_KEY:
        raise RuntimeError(
            "Copyleaks credentials are missing from .env"
        )

    url = (
        "https://id.copyleaks.com/v3/account/login/api"
    )

    response = requests.post(
        url,
        json={
            "email": COPYLEAKS_EMAIL,
            "key": COPYLEAKS_API_KEY
        },
        headers={
            "Content-Type": "application/json"
        },
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()

    data = response.json()

    token = (
        data.get("access_token")
        or data.get("accessToken")
    )

    if not token:
        raise RuntimeError(
            "Copyleaks did not return an access token."
        )

    return token


def get_auth_headers():
    token = get_access_token()

    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }


# ============================================================
# EXPORT CONFIGURATION
# ============================================================

def build_export_payload(export_id):
    """
    Builds an export request payload.

    IMPORTANT:
    Confirm the supported export fields and callback
    format against the API version enabled for your account
    before enabling live export requests.
    """

    if not WEBHOOK_BASE_URL.startswith("https://"):
        raise RuntimeError(
            "A valid HTTPS webhook URL is required."
        )

    return {
        "completionWebhook": (
            f"{WEBHOOK_BASE_URL}/webhook/export/"
            f"{export_id}/completed"
        ),
        "maxRetries": 3,
        "crawledVersion": {
            "endpoint": (
                f"{WEBHOOK_BASE_URL}/webhook/export/"
                f"{export_id}/crawled-version"
            ),
            "verb": "POST"
        },
        "results": {
            "endpoint": (
                f"{WEBHOOK_BASE_URL}/webhook/export/"
                f"{export_id}/results"
            ),
            "verb": "POST"
        }
    }


# ============================================================
# START EXPORT
# ============================================================

def start_export(scan_id, export_id=None):
    """
    Starts a Copyleaks export request.

    The endpoint and payload must be verified against the
    current Copyleaks API documentation before production use.
    """

    scan_id = safe_id(scan_id)

    if export_id is None:
        export_id = scan_id

    export_id = safe_id(export_id)

    payload = build_export_payload(
        export_id
    )

    headers = get_auth_headers()

    url = (
        f"{COPYLEAKS_API_BASE}/downloads/"
        f"{scan_id}/export/{export_id}"
    )

    response = requests.post(
        url,
        headers=headers,
        json=payload,
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()

    response_data = {}

    try:
        response_data = response.json()
    except ValueError:
        pass

    record = {
        "scan_id": scan_id,
        "export_id": export_id,
        "status": "requested",
        "request_payload": payload,
        "response": response_data,
        "created_at": utc_now(),
        "updated_at": utc_now(),
        "crawled_version": None,
        "results": [],
        "completed": False
    }

    save_json(
        export_id,
        record
    )

    return record


# ============================================================
# UPDATE EXPORT RECORD
# ============================================================

def update_export(export_id, updates):
    """
    Safely updates an export record.
    """

    export_id = safe_id(export_id)

    record = load_json(export_id)

    if record is None:
        record = {
            "export_id": export_id,
            "status": "created",
            "results": [],
            "completed": False,
            "created_at": utc_now()
        }

    if not isinstance(updates, dict):
        raise TypeError(
            "updates must be a dictionary"
        )

    record.update(updates)

    record["updated_at"] = utc_now()

    save_json(
        export_id,
        record
    )

    return record


# ============================================================
# CRAWLED VERSION CALLBACK
# ============================================================

def save_crawled_version(export_id, payload):
    """
    Stores the crawled-version callback data.
    """

    export_id = safe_id(export_id)

    if not isinstance(payload, dict):
        raise ValueError(
            "Invalid crawled-version payload"
        )

    record = load_json(export_id) or {
        "export_id": export_id,
        "results": [],
        "completed": False
    }

    record["crawled_version"] = payload
    record["crawled_version_received_at"] = utc_now()
    record["updated_at"] = utc_now()

    save_json(
        export_id,
        record
    )

    return record


# ============================================================
# RESULTS CALLBACK
# ============================================================

def save_export_result(export_id, payload):
    """
    Stores one export result callback.

    Does not assume that the callback contains a specific
    source schema.
    """

    export_id = safe_id(export_id)

    if not isinstance(payload, dict):
        raise ValueError(
            "Invalid export result payload"
        )

    record = load_json(export_id) or {
        "export_id": export_id,
        "results": [],
        "completed": False
    }

    results = safe_list(
        record.get("results")
    )

    results.append({
        "received_at": utc_now(),
        "payload": payload
    })

    record["results"] = results
    record["updated_at"] = utc_now()

    save_json(
        export_id,
        record
    )

    return record


# ============================================================
# EXPORT COMPLETION CALLBACK
# ============================================================

def complete_export(export_id, payload=None):
    """
    Marks export as completed.
    """

    export_id = safe_id(export_id)

    if payload is not None and not isinstance(payload, dict):
        raise ValueError(
            "Invalid completion payload"
        )

    record = load_json(export_id) or {
        "export_id": export_id,
        "results": []
    }

    record["status"] = "completed"
    record["completed"] = True
    record["completion_payload"] = (
        payload if isinstance(payload, dict) else {}
    )

    record["completed_at"] = utc_now()
    record["updated_at"] = utc_now()

    save_json(
        export_id,
        record
    )

    return record


# ============================================================
# GET EXPORT STATUS
# ============================================================

def get_export_status(export_id):
    """
    Returns locally stored export status.
    """

    record = load_json(export_id)

    if record is None:
        return {
            "export_id": safe_string(export_id),
            "status": "not_found",
            "completed": False
        }

    return {
        "export_id": record.get("export_id"),
        "scan_id": record.get("scan_id"),
        "status": record.get("status"),
        "completed": record.get("completed", False),
        "result_count": len(
            safe_list(record.get("results"))
        ),
        "created_at": record.get("created_at"),
        "updated_at": record.get("updated_at"),
        "completed_at": record.get("completed_at")
    }


# ============================================================
# GET COMPLETE EXPORT DATA
# ============================================================

def get_export_data(export_id):
    return load_json(export_id)


# ============================================================
# COMMAND LINE TEST
# ============================================================

if __name__ == "__main__":

    logging.basicConfig(
        level=logging.INFO
    )

    print("WRITEGUARD COPYLEAKS EXPORT MODULE")
    print("----------------------------------")

    print(
        "Credentials configured:",
        bool(COPYLEAKS_EMAIL and COPYLEAKS_API_KEY)
    )

    print(
        "HTTPS webhook configured:",
        WEBHOOK_BASE_URL.startswith("https://")
    )

    print(
        "Export directory:",
        EXPORT_DIR
    )

    print(
        "\nThis test does not submit an export request."
    )
