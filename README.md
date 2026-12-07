
# WriteGuard

### AI-Powered Writing Analysis and Plagiarism Detection Platform

WriteGuard is a web-based writing analysis platform designed to help users check plagiarism, identify grammar and spelling mistakes, and improve their writing quality.

## Features

- User Dashboard
- Plagiarism Checker
- Copyleaks Integration
- Free Web Search
- Grammar and Spelling Checker
- AI Detector Interface
- Writing Assistant
- Live Writing Editor
- My Documents
- Scan History
- PDF Analysis Report
- Annotated PDF Report

> Note: Some features may require additional API configuration or backend integration. Only implemented and verified features should be considered complete.

## Technology Stack

### Frontend
- HTML
- CSS
- JavaScript
- Bootstrap (if used in the interface)

### Backend
- Python
- Flask
- REST APIs

### Database
- MySQL

### External Services
- Copyleaks API
- LanguageTool API
- DuckDuckGo Search

### PDF Processing
- pypdf
- ReportLab
- python-docx

## Project Structure

```text
Plagiarism_Detector/
│
├── app.py
├── config.py
├── database.py
├── grammar_checker.py
├── plagiarism_engine.py
├── copyleaks_api.py
├── copyleaks_export.py
├── pdf_annotator.py
├── pdf_report.py
├── webhook.py
├── submit_test.py
├── requirements.txt
├── .env.example
├── .gitignore
│
├── documents/
├── scan_results/
├── uploads/
│
├── templates/
└── static/
    ├── css/
    ├── js/
    └── images/
```

## Installation

### 1. Clone the Repository

```bash
git clone YOUR_GITHUB_REPOSITORY_URL
cd Plagiarism_Detector
```

### 2. Create a Virtual Environment

```bash
python -m venv venv
```

### 3. Activate the Environment

Windows:

```bash
venv\Scripts\activate
```

### 4. Install Dependencies

```bash
python -m pip install -r requirements.txt
```

### 5. Configure Environment Variables

Create a `.env` file in the project root.

Use `.env.example` as a reference and enter your own credentials.

Never upload `.env` to GitHub.

### 6. Configure MySQL

Create the database:

```sql
CREATE DATABASE writeguard_db;
```

Configure the database username and password in `.env`.

The required tables must also exist before running the application.

### 7. Run the Application

```bash
python app.py
```

Open in your browser:

```text
http://127.0.0.1:5000
```

## Environment Variables

The application may use the following settings:

- SECRET_KEY
- MYSQL_HOST
- MYSQL_PORT
- MYSQL_USER
- MYSQL_PASSWORD
- MYSQL_DATABASE
- COPYLEAKS_EMAIL
- COPYLEAKS_API_KEY
- COPYLEAKS_WEBHOOK_BASE_URL
- ENABLE_COPYLEAKS
- ENABLE_FREE_WEB_SEARCH

## Security

- Keep API keys and passwords in `.env`.
- Do not commit private documents.
- Do not expose database credentials.
- Use HTTPS for production deployment.

## Project Status

This project is under development.

Implemented and incomplete features should be documented separately after integration and testing.

## Developer

**Project Name:** WriteGuard  
**Presenter:** Avirup Ghosh  
**College:** Seacom Engineering College  
**Team Size:** 4
