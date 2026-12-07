
import logging
import re
import requests

from typing import Optional


# ============================================================
# CONFIGURATION
# ============================================================

logger = logging.getLogger(__name__)

LANGUAGETOOL_API = (
    "https://api.languagetool.org/v2/check"
)

LANGUAGE = "en-US"

REQUEST_TIMEOUT = 25

MAX_CHUNK_SIZE = 18000

MAX_SUGGESTIONS = 5

# These names are ignored when they are the complete
# matched text. Add more proper names if necessary.
IGNORED_WORDS = {
    "abirup",
    "avirup",
    "ghosh",
    "writeguard"
}


# ============================================================
# TEXT HELPERS
# ============================================================

def safe_text(value, default=""):
    if value is None:
        return default

    try:
        return str(value)
    except Exception:
        return default


def normalize_word(value):
    return re.sub(
        r"[^a-zA-Z0-9]",
        "",
        safe_text(value)
    ).lower()


def should_ignore_match(original):
    """
    Ignore known proper names only when the complete
    matched text is one of the configured names.
    """

    normalized = normalize_word(original)

    return normalized in IGNORED_WORDS


def get_category(match):
    """
    Converts LanguageTool issue information into
    a simple WriteGuard category.
    """

    rule = match.get("rule", {})
    category = rule.get("category", {})

    issue_type = safe_text(
        match.get("type", {}).get("typeName", "")
    ).lower()

    category_name = safe_text(
        category.get("name", "")
    ).lower()

    rule_id = safe_text(
        rule.get("id", "")
    ).upper()

    combined = (
        issue_type + " " +
        category_name + " " +
        rule_id
    )

    if any(word in combined for word in (
        "misspelling",
        "spelling",
        "typo"
    )):
        return "Spelling"

    if any(word in combined for word in (
        "punctuation",
        "comma",
        "period"
    )):
        return "Punctuation"

    if any(word in combined for word in (
        "capital",
        "uppercase",
        "lowercase"
    )):
        return "Capitalization"

    if any(word in combined for word in (
        "style",
        "typography",
        "readability"
    )):
        return "Style"

    return "Grammar"


# ============================================================
# CHUNKING
# ============================================================

def split_text_into_chunks(
    text,
    max_size=MAX_CHUNK_SIZE
):
    """
    Splits long text into manageable chunks.

    Returns:
        List of (chunk_text, global_start_offset)
    """

    text = safe_text(text)

    if not text:
        return []

    chunks = []
    start = 0
    text_length = len(text)

    while start < text_length:

        end = min(
            start + max_size,
            text_length
        )

        if end < text_length:
            split_position = text.rfind(
                "\n",
                start,
                end
            )

            if split_position <= start:
                split_position = text.rfind(
                    " ",
                    start,
                    end
                )

            if split_position > start:
                end = split_position + 1

        chunk = text[start:end]

        if chunk:
            chunks.append((chunk, start))

        start = end

    return chunks


# ============================================================
# LANGUAGETOOL API
# ============================================================

def check_text_with_languagetool(
    text,
    language=LANGUAGE
):
    """
    Sends one text chunk to LanguageTool.

    Returns:
        LanguageTool response dictionary.
    """

    if not text or not text.strip():
        return {"matches": []}

    payload = {
        "text": text,
        "language": language,
        "enabledOnly": "false"
    }

    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json"
    }

    try:
        response = requests.post(
            LANGUAGETOOL_API,
            data=payload,
            headers=headers,
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()

        data = response.json()

        if not isinstance(data, dict):
            raise ValueError(
                "Invalid LanguageTool response."
            )

        return data

    except requests.Timeout as exc:
        logger.warning(
            "LanguageTool request timed out: %s",
            exc
        )

        raise RuntimeError(
            "Grammar checking timed out. Please try again."
        ) from exc

    except requests.RequestException as exc:
        logger.exception(
            "LanguageTool API request failed"
        )

        raise RuntimeError(
            "Could not connect to LanguageTool."
        ) from exc

    except ValueError as exc:
        logger.exception(
            "Invalid LanguageTool response"
        )

        raise RuntimeError(
            "LanguageTool returned an invalid response."
        ) from exc


# ============================================================
# MATCH NORMALIZATION
# ============================================================

def normalize_match(
    match,
    original_text,
    global_offset=0
):
    """
    Converts LanguageTool match into WriteGuard format.

    Offset is converted into the original full-document
    text position.
    """

    if not isinstance(match, dict):
        return None

    local_offset = match.get("offset")
    length = match.get("length")

    try:
        local_offset = int(local_offset)
        length = int(length)

    except (ValueError, TypeError):
        return None

    if local_offset < 0 or length <= 0:
        return None

    if local_offset + length > len(original_text):
        return None

    original = original_text[
        local_offset:local_offset + length
    ]

    if should_ignore_match(original):
        return None

    replacements = match.get(
        "replacements",
        []
    )

    suggestions = []

    if isinstance(replacements, list):
        for replacement in replacements:
            if not isinstance(replacement, dict):
                continue

            value = safe_text(
                replacement.get("value", "")
            )

            if value and value not in suggestions:
                suggestions.append(value)

            if len(suggestions) >= MAX_SUGGESTIONS:
                break

    rule = match.get("rule", {})

    if not isinstance(rule, dict):
        rule = {}

    message = safe_text(
        match.get("message"),
        "Writing issue detected"
    )

    short_message = safe_text(
        match.get("shortMessage")
    )

    category = get_category(match)

    return {
        "original": original,
        "original_text": original,
        "suggestion": (
            suggestions[0] if suggestions else ""
        ),
        "suggested_text": (
            suggestions[0] if suggestions else ""
        ),
        "suggestions": suggestions,
        "category": category,
        "issue_type": category,
        "type": category,
        "message": message,
        "explanation": (
            short_message or message
        ),
        "offset": global_offset + local_offset,
        "local_offset": local_offset,
        "length": length,
        "error_length": length,
        "rule_id": safe_text(rule.get("id")),
        "context": match.get("context", {})
    }


# ============================================================
# MAIN GRAMMAR CHECKER
# ============================================================

def check_grammar(
    text,
    language=LANGUAGE
):
    """
    Checks grammar and spelling for a complete document.

    Returns:
        List of normalized issue dictionaries.

    Each issue contains:
        original
        suggestion
        suggestions
        category
        message
        offset
        length
    """

    text = safe_text(text)

    if not text.strip():
        return []

    chunks = split_text_into_chunks(text)

    all_errors = []

    for chunk, global_start in chunks:

        try:
            response_data = check_text_with_languagetool(
                chunk,
                language=language
            )

        except RuntimeError:
            # Do not silently report zero errors if the
            # grammar service is unavailable.
            raise

        matches = response_data.get(
            "matches",
            []
        )

        if not isinstance(matches, list):
            continue

        for match in matches:

            normalized = normalize_match(
                match,
                chunk,
                global_offset=global_start
            )

            if normalized:
                all_errors.append(normalized)

    # Remove duplicate results.
    unique_errors = []
    seen = set()

    for error in all_errors:

        identity = (
            error["offset"],
            error["length"],
            error["original"],
            error["rule_id"]
        )

        if identity in seen:
            continue

        seen.add(identity)
        unique_errors.append(error)

    unique_errors.sort(
        key=lambda item: item["offset"]
    )

    return unique_errors


# ============================================================
# APPLY CORRECTIONS
# ============================================================

def apply_corrections(
    text,
    errors,
    selected_corrections=None
):
    """
    Applies grammar corrections to original text.

    Args:
        text:
            Original document text.

        errors:
            List returned by check_grammar().

        selected_corrections:
            Optional dictionary:
                {error_index: replacement_text}

            If not supplied, first suggestion is used.

    Returns:
        Corrected text.
    """

    text = safe_text(text)

    if not isinstance(errors, list):
        return text

    selected_corrections = (
        selected_corrections
        if isinstance(selected_corrections, dict)
        else {}
    )

    corrections = []

    for index, error in enumerate(errors):

        if not isinstance(error, dict):
            continue

        try:
            offset = int(error.get("offset"))
            length = int(error.get("length"))

        except (ValueError, TypeError):
            continue

        if offset < 0 or length <= 0:
            continue

        if offset + length > len(text):
            continue

        original = text[
            offset:offset + length
        ]

        expected_original = safe_text(
            error.get("original")
            or error.get("original_text")
        )

        # Avoid replacing the wrong text.
        if expected_original and original != expected_original:
            continue

        replacement = selected_corrections.get(
            index,
            error.get("suggestion")
            or error.get("suggested_text")
        )

        if replacement is None:
            continue

        replacement = safe_text(replacement)

        if not replacement:
            continue

        corrections.append((
            offset,
            length,
            replacement
        ))

    # Apply from end to beginning so offsets remain valid.
    corrections.sort(
        key=lambda item: item[0],
        reverse=True
    )

    last_start = len(text) + 1

    for offset, length, replacement in corrections:

        # Avoid overlapping corrections.
        if offset + length > last_start:
            continue

        text = (
            text[:offset]
            + replacement
            + text[offset + length:]
        )

        last_start = offset

    return text


# ============================================================
# CATEGORY SUMMARY
# ============================================================

def get_grammar_summary(errors):
    """
    Returns issue counts by category.
    """

    summary = {
        "total": 0,
        "spelling": 0,
        "grammar": 0,
        "punctuation": 0,
        "capitalization": 0,
        "style": 0
    }

    if not isinstance(errors, list):
        return summary

    summary["total"] = len(errors)

    for error in errors:

        if not isinstance(error, dict):
            continue

        category = safe_text(
            error.get("category")
        ).lower()

        if category == "spelling":
            summary["spelling"] += 1

        elif category == "punctuation":
            summary["punctuation"] += 1

        elif category == "capitalization":
            summary["capitalization"] += 1

        elif category == "style":
            summary["style"] += 1

        else:
            summary["grammar"] += 1

    return summary


# ============================================================
# COMMAND LINE TEST
# ============================================================

if __name__ == "__main__":

    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s: %(message)s"
    )

    sample_text = (
        "My name is Abirup Ghosh. "
        "I am a B.Tech student. "
        "I has a book and he go to school."
    )

    print("\n====================================")
    print("       WRITEGUARD GRAMMAR CHECK")
    print("====================================")

    try:
        detected_errors = check_grammar(
            sample_text
        )

        print("\nOriginal Text:")
        print(sample_text)

        print("\nDetected Issues:")

        for index, error in enumerate(
            detected_errors,
            start=1
        ):
            print(f"\nIssue {index}")
            print("Original:", error["original"])
            print("Category:", error["category"])
            print("Suggestion:", error["suggestion"])
            print("Message:", error["message"])
            print("Offset:", error["offset"])
            print("Length:", error["length"])

        print("\nSummary:")
        print(get_grammar_summary(detected_errors))

        corrected_text = apply_corrections(
            sample_text,
            detected_errors
        )

        print("\nCorrected Text:")
        print(corrected_text)

    except Exception as exc:
        print("\nGrammar check failed:")
        print(exc)

    print("\n====================================")
