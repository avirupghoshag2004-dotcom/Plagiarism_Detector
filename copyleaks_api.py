
import os
import logging
import requests

from pathlib import Path
from dotenv import load_dotenv


# =====================================================
# CONFIGURATION
# =====================================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

logger = logging.getLogger("WriteGuard-Copyleaks")

COPYLEAKS_EMAIL = os.getenv(
    "COPYLEAKS_EMAIL", ""
).strip()

COPYLEAKS_API_KEY = os.getenv(
    "COPYLEAKS_API_KEY", ""
).strip()

COPYLEAKS_SANDBOX = (
    os.getenv("COPYLEAKS_SANDBOX", "false").lower()
    in ("true", "1", "yes", "on")
)

AUTH_URL = (
    "https://id.copyleaks.com/v3/account/login/api"
)

API_BASE_URL = (
    "https://sandbox-api.copyleaks.com/v3"
    if COPYLEAKS_SANDBOX
    else "https://api.copyleaks.com/v3"
)

TIMEOUT = 60


# =====================================================
# CONFIGURATION CHECK
# =====================================================

def check_configuration():

    if not COPYLEAKS_EMAIL:

        return {
            "success": False,
            "message": "COPYLEAKS_EMAIL is missing."
        }

    if not COPYLEAKS_API_KEY:

        return {
            "success": False,
            "message": "COPYLEAKS_API_KEY is missing."
        }

    return {
        "success": True,
        "message": "Copyleaks configuration found."
    }


# =====================================================
# AUTHENTICATION
# =====================================================

def get_access_token():

    config = check_configuration()

    if not config["success"]:

        raise ValueError(
            config["message"]
        )

    payload = {
        "email": COPYLEAKS_EMAIL,
        "key": COPYLEAKS_API_KEY
    }

    response = requests.post(
        AUTH_URL,
        json=payload,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json"
        },
        timeout=TIMEOUT
    )

    if not response.ok:

        raise RuntimeError(
            "Copyleaks authentication failed: "
            + response.text[:1000]
        )

    try:

        data = response.json()

    except ValueError:

        raise RuntimeError(
            "Invalid authentication response."
        )

    token = (
        data.get("access_token")
        or data.get("accessToken")
    )

    if not token:

        raise RuntimeError(
            "Access token not found in response."
        )

    return token


# =====================================================
# AUTHORIZATION HEADERS
# =====================================================

def get_auth_headers():

    token = get_access_token()

    return {

        "Authorization": f"Bearer {token}",

        "Content-Type": "application/json",

        "Accept": "application/json"

    }


# =====================================================
# API REQUEST HELPER
# =====================================================

def copyleaks_request(
    method,
    endpoint,
    json_data=None,
    timeout=TIMEOUT
):

    if not isinstance(endpoint, str):

        raise ValueError(
            "Invalid API endpoint."
        )

    if endpoint.startswith("http://") or endpoint.startswith("https://"):

        raise ValueError(
            "Pass a relative API endpoint, not a full URL."
        )

    endpoint = endpoint.lstrip("/")

    url = f"{API_BASE_URL}/{endpoint}"

    headers = get_auth_headers()

    response = requests.request(
        method=method.upper(),
        url=url,
        headers=headers,
        json=json_data,
        timeout=timeout
    )

    if not response.ok:

        raise RuntimeError(
            f"Copyleaks API error ({response.status_code}): "
            f"{response.text[:1000]}"
        )

    if response.status_code == 204 or not response.content:

        return {
            "success": True,
            "status_code": response.status_code
        }

    try:

        return response.json()

    except ValueError:

        return {
            "success": True,
            "status_code": response.status_code,
            "message": response.text[:500]
        }


# =====================================================
# SCAN STATUS
# =====================================================

def get_scan_status(scan_id):

    if not scan_id:

        raise ValueError(
            "Scan ID is required."
        )

    endpoint = (
        f"scans/{scan_id}/status"
    )

    return copyleaks_request(
        "GET",
        endpoint
    )


# =====================================================
# ACCOUNT INFORMATION
# =====================================================

def get_account_info():

    return copyleaks_request(
        "GET",
        "account/credits"
    )


# =====================================================
# HEALTH CHECK
# =====================================================

def test_copyleaks_connection():

    try:

        token = get_access_token()

        return {

            "success": bool(token),

            "message": "Authentication successful.",

            "sandbox": COPYLEAKS_SANDBOX

        }

    except Exception as error:

        logger.exception(
            "Copyleaks connection test failed"
        )

        return {

            "success": False,

            "message": str(error),

            "sandbox": COPYLEAKS_SANDBOX

        }
