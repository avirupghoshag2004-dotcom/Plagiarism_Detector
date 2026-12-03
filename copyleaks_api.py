
import os
import requests
from dotenv import load_dotenv

# Load credentials from .env
load_dotenv()

EMAIL = os.getenv("COPYLEAKS_EMAIL")
API_KEY = os.getenv("COPYLEAKS_API_KEY")

# Copyleaks authentication URL
LOGIN_URL = "https://id.copyleaks.com/v3/account/login/api"


def authenticate():

    if not EMAIL or not API_KEY:
        print("Error: Email or API key missing in .env")
        return None

    payload = {
        "email": EMAIL,
        "key": API_KEY
    }

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

    try:
        response = requests.post(
            LOGIN_URL,
            json=payload,
            headers=headers,
            timeout=30
        )

        response.raise_for_status()

        data = response.json()
        token = data.get("access_token")

        if not token:
            print("Authentication failed: Token not received.")
            return None

        print("Copyleaks authentication successful!")
        print("Access token received successfully.")

        return token

    except requests.exceptions.RequestException as error:
        print("Authentication error:", error)
        return None


if __name__ == "__main__":
    authenticate()
