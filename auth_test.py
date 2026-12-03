
import os
from dotenv import load_dotenv
from copyleaks.copyleaks import Copyleaks
from copyleaks.exceptions.command_error import CommandError

# Load API credentials
load_dotenv()

EMAIL = os.getenv("COPYLEAKS_EMAIL")
API_KEY = os.getenv("COPYLEAKS_API_KEY")

# Check credentials
if not EMAIL or not API_KEY:
    print("Error: API credentials not found!")
    exit()

# Connect to Copyleaks
try:
    print("Connecting to Copyleaks...")

    auth_token = Copyleaks.login(EMAIL, API_KEY)

    print("Successfully connected!")
    print("Authentication completed.")

except CommandError as error:
    print("Authentication failed!")
    print(error)

except Exception as error:
    print("Something went wrong!")
    print(error)
