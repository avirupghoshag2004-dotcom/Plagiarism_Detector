
import requests


# ==========================================
# CONFIGURATION
# ==========================================

LANGUAGE_TOOL_URL = "https://api.languagetool.org/v2/check"

LANGUAGE = "en-US"

MAX_TEXT_LENGTH = 20000


# ==========================================
# GRAMMAR CHECKER
# ==========================================

def check_grammar(text):

    if not text or not text.strip():

        return {
            "success": False,
            "errors": [],
            "total_errors": 0,
            "error": "Document text is empty."
        }

    text_to_check = text[:MAX_TEXT_LENGTH]

    try:

        response = requests.post(
            LANGUAGE_TOOL_URL,
            data={
                "text": text_to_check,
                "language": LANGUAGE
            },
            timeout=60
        )

        response.raise_for_status()

        data = response.json()

        errors = []

        for match in data.get("matches", []):

            offset = match.get("offset", 0)
            length = match.get("length", 0)

            # Actual incorrect word or phrase
            original = text_to_check[
                offset:offset + length
            ]

            # Suggested corrections
            suggestions = [
                item.get("value", "")
                for item in match.get("replacements", [])
                if item.get("value")
            ]

            rule = match.get("rule", {})

            category = (
                rule.get("category", {}).get("name")
                or "Other"
            )

            errors.append({

                "message": match.get(
                    "message", "Grammar issue detected."
                ),

                "original": original,

                "error_text": original,

                "context": match.get(
                    "context", {}
                ).get("text", ""),

                "suggestions": suggestions,

                "replacements": suggestions,

                "category": category,

                "rule_id": rule.get("id", ""),

                "offset": offset,

                "length": length

            })

        return {

            "success": True,

            "errors": errors,

            "total_errors": len(errors),

            "checked_characters": len(text_to_check),

            "truncated": len(text) > MAX_TEXT_LENGTH

        }

    except requests.exceptions.Timeout:

        return {

            "success": False,

            "errors": [],

            "total_errors": 0,

            "error": "Grammar checking request timed out."

        }

    except requests.exceptions.RequestException as error:

        return {

            "success": False,

            "errors": [],

            "total_errors": 0,

            "error": str(error)

        }

    except (ValueError, KeyError, TypeError) as error:

        return {

            "success": False,

            "errors": [],

            "total_errors": 0,

            "error": str(error)

        }
