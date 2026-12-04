
import requests

def check_grammar(text):

    if not text or not text.strip():
        return {
            "success": False,
            "errors": [],
            "total_errors": 0
        }

    url = "https://api.languagetool.org/v2/check"

    try:
        response = requests.post(
            url,
            data={
                "text": text[:20000],
                "language": "en-US"
            },
            timeout=30
        )

        response.raise_for_status()

        data = response.json()

        errors = []

        for match in data.get("matches", []):

            replacements = [
                item.get("value", "")
                for item in match.get("replacements", [])
            ]

            errors.append({
                "message": match.get("message", ""),
                "context": match.get("context", {}).get("text", ""),
                "error_text": match.get("context", {}).get("text", ""),
                "suggestions": replacements,
                "category": match.get("rule", {}).get(
                    "category", {}
                ).get("name", "Other"),
                "offset": match.get("offset", 0),
                "length": match.get("length", 0)
            })

        return {
            "success": True,
            "errors": errors,
            "total_errors": len(errors)
        }

    except requests.RequestException as error:

        return {
            "success": False,
            "errors": [],
            "total_errors": 0,
            "error": str(error)
        }
