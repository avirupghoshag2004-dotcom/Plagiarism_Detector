
import json
import logging
import re

from pathlib import Path
from datetime import datetime


logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
SCAN_FOLDER = BASE_DIR / "scan_results"

SCAN_FOLDER.mkdir(
    parents=True,
    exist_ok=True
)


# =====================================================
# BASIC HELPERS
# =====================================================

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


def safe_number(value):

    try:

        number = float(value)

        if number != number:
            return None

        if number in (
            float("inf"),
            float("-inf")
        ):
            return None

        return number

    except (ValueError, TypeError):

        return None


def safe_text(value, default="Not Available"):

    if value is None or value == "":
        return default

    return str(value)


# =====================================================
# JSON STORAGE
# =====================================================

def get_result_path(scan_id):

    if not valid_scan_id(scan_id):
        raise ValueError("Invalid scan ID")

    return SCAN_FOLDER / f"{scan_id}.json"


def save_scan_result(scan_id, data):

    if not isinstance(data, dict):

        raise ValueError(
            "Result must be a dictionary"
        )

    path = get_result_path(scan_id)

    temporary = path.with_suffix(
        ".json.tmp"
    )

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


def load_scan_result(scan_id):

    try:

        path = get_result_path(scan_id)

        if not path.is_file():
            return None

        with open(
            path,
            "r",
            encoding="utf-8"
        ) as file:

            result = json.load(file)

        return (
            result
            if isinstance(result, dict)
            else None
        )

    except Exception:

        logger.exception(
            "Could not load scan result"
        )

        return None


# =====================================================
# SCAN ID EXTRACTION
# =====================================================

def extract_scan_id(payload):

    if not isinstance(payload, dict):
        return None

    scanned_document = payload.get(
        "scannedDocument"
    ) or {}

    if not isinstance(scanned_document, dict):
        scanned_document = {}

    candidates = [
        payload.get("scanId"),
        payload.get("scan_id"),
        scanned_document.get("scanId"),
        scanned_document.get("scan_id"),
        payload.get("id")
    ]

    for candidate in candidates:

        if valid_scan_id(candidate):
            return candidate

    return None


# =====================================================
# STATUS EXTRACTION
# =====================================================

def extract_status(payload):

    if not isinstance(payload, dict):
        return "unknown"

    status = (
        payload.get("status")
        or payload.get("scanStatus")
        or payload.get("event")
    )

    if isinstance(status, str):

        return status.lower()

    return "unknown"


# =====================================================
# SOURCE NORMALIZATION
# =====================================================

def normalize_source(source, source_type="Unknown"):

    if not isinstance(source, dict):

        return {
            "title": str(source),
            "url": None,
            "similarity": None,
            "source_type": source_type
        }

    title = (
        source.get("title")
        or source.get("name")
        or source.get("matchedTitle")
        or source.get("filename")
    )

    url = (
        source.get("url")
        or source.get("link")
        or source.get("sourceUrl")
        or source.get("matchedUrl")
    )

    similarity = (
        source.get("similarity")
        or source.get("percentage")
        or source.get("matchPercentage")
        or source.get("score")
    )

    return {

        "title": safe_text(title),

        "url": safe_text(url, None),

        "similarity": safe_number(similarity),

        "source_type": source_type
    }


def normalize_sources(results):

    if not isinstance(results, dict):
        results = {}

    categories = (
        "internet",
        "database",
        "batch",
        "repositories",
        "internalAIData"
    )

    normalized = {}

    for category in categories:

        source_list = results.get(
            category,
            []
        )

        if not isinstance(source_list, list):
            source_list = []

        normalized[category] = [
            normalize_source(
                item,
                category
            )
            for item in source_list
        ]

    return normalized


# =====================================================
# WRITING FEEDBACK
# =====================================================

def extract_writing_feedback(payload):

    if not isinstance(payload, dict):
        return {}

    results = payload.get("results") or {}

    if not isinstance(results, dict):
        results = {}

    feedback = (
        results.get("writingFeedback")
        or payload.get("writingFeedback")
        or {}
    )

    return (
        feedback
        if isinstance(feedback, dict)
        else {}
    )


# =====================================================
# COPYLEAKS SCORE
# =====================================================

def extract_copyleaks_score(payload):

    if not isinstance(payload, dict):
        return None

    results = payload.get("results") or {}

    if not isinstance(results, dict):
        results = {}

    score_data = results.get("score") or {}

    if isinstance(score_data, dict):

        score = score_data.get(
            "aggregatedScore"
        )

        if score is None:
            score = score_data.get("score")

    else:

        score = score_data

    if score is None:
        score = payload.get("plagiarismScore")

    if isinstance(score, dict):

        score = score.get(
            "aggregatedScore"
        )

    score = safe_number(score)

    if score is None:
        return None

    if not 0 <= score <= 100:
        return None

    return score


# =====================================================
# COPYLEAKS RESULT NORMALIZATION
# =====================================================

def normalize_copyleaks_result(payload):

    if not isinstance(payload, dict):

        raise ValueError(
            "Invalid Copyleaks webhook payload"
        )

    scan_id = extract_scan_id(payload)

    status = extract_status(payload)

    results = payload.get("results") or {}

    if not isinstance(results, dict):
        results = {}

    scanned_document = payload.get(
        "scannedDocument"
    ) or {}

    if not isinstance(scanned_document, dict):
        scanned_document = {}

    writing_feedback = extract_writing_feedback(
        payload
    )

    score = extract_copyleaks_score(
        payload
    )

    sources = normalize_sources(
        results
    )

    error = payload.get("error")

    total_words = (
        scanned_document.get("totalWords")
        or payload.get("totalWords")
    )

    return {

        "scan_id": scan_id,

        "status": status,

        "plagiarism_score": score,

        "sources": sources,

        "writing_feedback": writing_feedback,

        "total_words": safe_number(total_words),

        "error": error,

        "received_at": datetime.now().isoformat(),

        "raw_payload": payload
    }


# =====================================================
# PROCESS WEBHOOK
# =====================================================

def process_webhook(payload, scan_id=None, status=None):

    if not isinstance(payload, dict):

        return {
            "success": False,
            "message": "Invalid webhook payload"
        }

    normalized = normalize_copyleaks_result(
        payload
    )

    actual_scan_id = (
        scan_id
        or normalized.get("scan_id")
    )

    if not valid_scan_id(actual_scan_id):

        return {
            "success": False,
            "message": "Scan ID missing or invalid"
        }

    result = load_scan_result(
        actual_scan_id
    )

    if result is None:

        return {
            "success": False,
            "message": "Existing scan result not found",
            "scan_id": actual_scan_id
        }

    webhook_status = (
        str(status).lower()
        if status
        else normalized["status"]
    )

    error = normalized.get("error")

    failed = (
        webhook_status in (
            "failed",
            "failure",
            "error"
        )
        or bool(error)
    )

    result["copyleaks_sources"] = (
        normalized["sources"]
    )

    result["score_details"] = (
        normalized.get("raw_payload", {})
        .get("results", {})
        .get("score", {})
    )

    result["writing_feedback"] = (
        normalized["writing_feedback"]
    )

    result["webhook_received_at"] = (
        normalized["received_at"]
    )

    result["copyleaks_webhook_status"] = (
        webhook_status
    )

    if normalized.get("total_words") is not None:

        result["total_words"] = int(
            normalized["total_words"]
        )

    if failed:

        result["copyleaks_status"] = "error"

        result["copyleaks_error"] = safe_text(
            error,
            "Copyleaks scan failed"
        )

        free_result = result.get(
            "free_plagiarism"
        ) or {}

        result["status"] = (
            "completed"
            if free_result.get("success")
            else "error"
        )

    elif webhook_status in (
        "completed",
        "complete",
        "success"
    ):

        result["copyleaks_status"] = "completed"

        result["plagiarism_score"] = (
            normalized["plagiarism_score"]
        )

        result["status"] = "completed"

    else:

        result["copyleaks_status"] = webhook_status

    save_scan_result(
        actual_scan_id,
        result
    )

    return {

        "success": True,

        "scan_id": actual_scan_id,

        "status": result.get("status"),

        "copyleaks_status": result.get(
            "copyleaks_status"
        ),

        "plagiarism_score": result.get(
            "plagiarism_score"
        ),

        "free_plagiarism_score": result.get(
            "free_plagiarism_score"
        ),

        "message": "Webhook processed successfully."
    }


# =====================================================
# COMPATIBILITY ALIASES
# =====================================================

def save_result(scan_id, data):

    return save_scan_result(
        scan_id,
        data
    )


def get_result(scan_id):

    return load_scan_result(
        scan_id
    )
