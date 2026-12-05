
# WriteGuard - Plagiarism & Grammar Checker

WriteGuard is a Flask-based document analysis application designed to check plagiarism and identify grammar and spelling issues.

## Features

- Upload TXT, PDF and DOCX documents
- Online plagiarism scanning using Copyleaks API
- Grammar and spelling checking using LanguageTool
- Scan status tracking
- Matched source information
- Analysis report page
- Dashboard with scan statistics
- Scan history

## Technologies Used

- Python
- Flask
- HTML
- CSS
- JavaScript
- Copyleaks API
- LanguageTool API

## Project Structure

```text
Plagiarism_Detector/
│
├── app.py
├── submit_test.py
├── grammar_checker.py
├── requirements.txt
├── .env
├── .env.example
├── .gitignore
├── README.md
│
├── documents/
│
├── scan_results/
│
└── templates/
    ├── index.html
    ├── dashboard.html
    ├── result.html
    └── history.html
```

## Requirements

- Python 3.10 or newer
- Copyleaks API account
- Internet connection
- ngrok account for receiving webhook callbacks during local development

## Installation

### 1. Clone the repository

```bash
git clone YOUR_GITHUB_REPOSITORY_URL
cd Plagiarism_Detector
```

### 2. Create a virtual environment

```bash
python -m venv venv
```

### 3. Activate the virtual environment

Windows PowerShell:

```powershell
.\venv\Scripts\Activate.ps1
```

### 4. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 5. Configure environment variables

Create a `.env` file in the project root.

Add:

```dotenv
SECRET_KEY=your_random_secret_key

COPYLEAKS_EMAIL=your_registered_email@example.com
COPYLEAKS_API_KEY=your_copyleaks_api_key

COPYLEAKS_WEBHOOK_BASE_URL=https://your-ngrok-domain.ngrok-free.app

COPYLEAKS_SANDBOX=false
```

Replace the example values with your own credentials and webhook URL.

Never upload your `.env` file or API credentials to GitHub.

## Copyleaks Webhook Setup

1. Start your Flask application.
2. Start an ngrok tunnel pointing to port 5000.
3. Copy the HTTPS ngrok URL.
4. Set it as `COPYLEAKS_WEBHOOK_BASE_URL` in `.env`.
5. Restart Flask after changing the environment variable.
6. Submit a document and wait for the Copyleaks webhook response.

The webhook endpoint used by this application is:

```text
/webhook/<status>/<scan_id>
```

Keep your ngrok tunnel running while a local scan is waiting for its callback.

## Run the Application

```bash
python app.py
```

Open your browser:

```text
http://127.0.0.1:5000
```

## Supported File Formats

| File Format | Extension |
|---|---|
| Text | .txt |
| PDF | .pdf |
| Word Document | .docx |

## Important Notes

- A plagiarism result is available only after Copyleaks successfully processes the document and returns its results.
- Pending scans may take time to complete.
- Grammar checking requires an internet connection.
- The public LanguageTool service may have request and text-length limits.
- Real Copyleaks scans may consume account credits.
- Sandbox mode is intended for testing.

## Security

- Keep API credentials private.
- Do not commit `.env`.
- Do not upload private documents or scan results.
- Use HTTPS for public deployment.
- Add appropriate authentication and webhook verification before production deployment.

## Disclaimer

WriteGuard is a document analysis tool. Plagiarism similarity results should be reviewed manually and do not independently establish academic misconduct.

## Author

WriteGuard Project
