
import os
import logging

import mysql.connector
from mysql.connector import Error

from dotenv import load_dotenv
from pathlib import Path


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

logger = logging.getLogger(__name__)

MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
MYSQL_USER = os.getenv("MYSQL_USER", "")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "writeguard_db")


# ============================================================
# DATABASE CONNECTION
# ============================================================

def get_db_connection():
    """
    Creates a MySQL connection.

    Returns:
        MySQL connection object or None.
    """

    try:
        connection = mysql.connector.connect(
            host=MYSQL_HOST,
            port=MYSQL_PORT,
            user=MYSQL_USER,
            password=MYSQL_PASSWORD,
            database=MYSQL_DATABASE,
            charset="utf8mb4",
            use_unicode=True,
            connection_timeout=10
        )

        if connection.is_connected():
            return connection

        return None

    except Error:
        logger.exception("MySQL connection failed")
        return None


# ============================================================
# INTERNAL DATABASE HELPERS
# ============================================================

def execute_query(query, values=None, fetch=False, many=False):
    """
    Executes a query safely and closes cursor/connection.

    Returns:
        Fetched rows, last inserted ID, True or None.
    """

    connection = get_db_connection()

    if connection is None:
        logger.error("Database connection unavailable")
        return None

    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        if many:
            cursor.executemany(query, values or [])
        else:
            cursor.execute(query, values or ())

        if fetch:
            return cursor.fetchall()

        connection.commit()

        if cursor.lastrowid:
            return cursor.lastrowid

        return True

    except Error:
        connection.rollback()
        logger.exception("Database query failed")
        return None

    finally:
        if cursor:
            cursor.close()

        if connection.is_connected():
            connection.close()


def execute_one(query, values=None):
    """
    Fetches one row from the database.
    """

    connection = get_db_connection()

    if connection is None:
        return None

    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(query, values or ())
        return cursor.fetchone()

    except Error:
        logger.exception("Database fetch failed")
        return None

    finally:
        if cursor:
            cursor.close()

        if connection.is_connected():
            connection.close()


# ============================================================
# DOCUMENT FUNCTIONS
# ============================================================

def save_document(
    filename,
    file_path,
    total_words=0,
    user_id=None
):
    """
    Saves uploaded document information.

    Existing documents table columns:
        user_id
        filename
        file_path
        total_words
    """

    query = """
        INSERT INTO documents
        (
            user_id,
            filename,
            file_path,
            total_words
        )
        VALUES (%s, %s, %s, %s)
    """

    return execute_query(
        query,
        (
            user_id,
            filename,
            file_path,
            int(total_words or 0)
        )
    )


def get_document_by_id(document_id):
    query = """
        SELECT *
        FROM documents
        WHERE id = %s
        LIMIT 1
    """

    return execute_one(query, (document_id,))


def get_previous_documents(limit=50):
    query = """
        SELECT *
        FROM documents
        ORDER BY uploaded_at DESC
        LIMIT %s
    """

    return execute_query(
        query,
        (int(limit),),
        fetch=True
    ) or []


def get_all_documents(limit=100):
    query = """
        SELECT *
        FROM documents
        ORDER BY uploaded_at DESC
        LIMIT %s
    """

    return execute_query(
        query,
        (int(limit),),
        fetch=True
    ) or []


# ============================================================
# SCAN FUNCTIONS
# ============================================================

def create_scan(document_id, scan_uuid=None):
    """
    Creates a new scan record.

    Existing scans table columns:
        document_id
        scan_status
        plagiarism_score
        grammar_errors
        writing_score
        scan_uuid
    """

    if scan_uuid:
        query = """
            INSERT INTO scans
            (
                document_id,
                scan_status,
                scan_uuid
            )
            VALUES (%s, %s, %s)
        """

        return execute_query(
            query,
            (
                document_id,
                "pending",
                scan_uuid
            )
        )

    query = """
        INSERT INTO scans
        (
            document_id,
            scan_status
        )
        VALUES (%s, %s)
    """

    return execute_query(
        query,
        (
            document_id,
            "pending"
        )
    )


def update_scan(
    scan_id,
    scan_status=None,
    plagiarism_score=None,
    grammar_errors=None,
    writing_score=None,
    scan_uuid=None
):
    """
    Updates an existing scan using its database ID.
    Only supplied values are updated.
    """

    updates = []
    values = []

    if scan_status is not None:
        updates.append("scan_status = %s")
        values.append(scan_status)

    if plagiarism_score is not None:
        updates.append("plagiarism_score = %s")
        values.append(plagiarism_score)

    if grammar_errors is not None:
        updates.append("grammar_errors = %s")
        values.append(int(grammar_errors))

    if writing_score is not None:
        updates.append("writing_score = %s")
        values.append(writing_score)

    if scan_uuid is not None:
        updates.append("scan_uuid = %s")
        values.append(scan_uuid)

    if not updates:
        return False

    values.append(scan_id)

    query = f"""
        UPDATE scans
        SET {", ".join(updates)}
        WHERE id = %s
    """

    return execute_query(query, tuple(values))


def update_scan_by_uuid(
    scan_uuid,
    scan_status=None,
    plagiarism_score=None,
    grammar_errors=None,
    writing_score=None
):
    updates = []
    values = []

    if scan_status is not None:
        updates.append("scan_status = %s")
        values.append(scan_status)

    if plagiarism_score is not None:
        updates.append("plagiarism_score = %s")
        values.append(plagiarism_score)

    if grammar_errors is not None:
        updates.append("grammar_errors = %s")
        values.append(int(grammar_errors))

    if writing_score is not None:
        updates.append("writing_score = %s")
        values.append(writing_score)

    if not updates:
        return False

    values.append(scan_uuid)

    query = f"""
        UPDATE scans
        SET {", ".join(updates)}
        WHERE scan_uuid = %s
    """

    return execute_query(query, tuple(values))


def get_scan_by_id(scan_id):
    query = """
        SELECT *
        FROM scans
        WHERE id = %s
        LIMIT 1
    """

    return execute_one(query, (scan_id,))


def get_scan_by_uuid(scan_uuid):
    query = """
        SELECT *
        FROM scans
        WHERE scan_uuid = %s
        LIMIT 1
    """

    return execute_one(query, (scan_uuid,))


def get_all_scan_records(limit=100):
    query = """
        SELECT
            s.id AS scan_id,
            s.document_id,
            s.scan_status,
            s.plagiarism_score,
            s.grammar_errors,
            s.writing_score,
            s.scan_date,
            s.scan_uuid,
            d.filename,
            d.file_path,
            d.total_words,
            d.uploaded_at
        FROM scans s
        LEFT JOIN documents d
            ON s.document_id = d.id
        ORDER BY s.scan_date DESC
        LIMIT %s
    """

    return execute_query(
        query,
        (int(limit),),
        fetch=True
    ) or []


# ============================================================
# GRAMMAR ISSUE FUNCTIONS
# ============================================================

def save_grammar_issues(document_id, errors):
    """
    Saves grammar issues for a document.

    Existing grammar_issues columns:
        document_id
        original_text
        suggested_text
        issue_type
        explanation
    """

    if not isinstance(errors, list):
        return False

    if not errors:
        return True

    query = """
        INSERT INTO grammar_issues
        (
            document_id,
            original_text,
            suggested_text,
            issue_type,
            explanation
        )
        VALUES (%s, %s, %s, %s, %s)
    """

    values = []

    for error in errors:
        if not isinstance(error, dict):
            continue

        original = (
            error.get("original")
            or error.get("original_text")
            or error.get("error_text")
            or ""
        )

        suggestion = (
            error.get("suggestion")
            or error.get("suggested_text")
            or error.get("suggestedText")
            or ""
        )

        issue_type = (
            error.get("category")
            or error.get("issue_type")
            or error.get("type")
            or "Grammar"
        )

        explanation = (
            error.get("message")
            or error.get("explanation")
            or error.get("description")
            or ""
        )

        values.append((
            document_id,
            str(original),
            str(suggestion),
            str(issue_type),
            str(explanation)
        ))

    if not values:
        return True

    return execute_query(
        query,
        values,
        many=True
    )


def get_grammar_issues(document_id):
    query = """
        SELECT *
        FROM grammar_issues
        WHERE document_id = %s
        ORDER BY id ASC
    """

    return execute_query(
        query,
        (document_id,),
        fetch=True
    ) or []


# ============================================================
# WRITING SUGGESTION FUNCTIONS
# ============================================================

def save_writing_suggestions(document_id, suggestions):
    """
    Saves writing suggestions.

    Existing writing_suggestions columns:
        document_id
        original_text
        suggestion
        suggestion_type
    """

    if not isinstance(suggestions, list):
        return False

    if not suggestions:
        return True

    query = """
        INSERT INTO writing_suggestions
        (
            document_id,
            original_text,
            suggestion,
            suggestion_type
        )
        VALUES (%s, %s, %s, %s)
    """

    values = []

    for item in suggestions:
        if not isinstance(item, dict):
            continue

        original = (
            item.get("original")
            or item.get("original_text")
            or ""
        )

        suggestion = (
            item.get("suggestion")
            or item.get("suggested_text")
            or ""
        )

        suggestion_type = (
            item.get("type")
            or item.get("suggestion_type")
            or "Writing"
        )

        values.append((
            document_id,
            str(original),
            str(suggestion),
            str(suggestion_type)
        ))

    if not values:
        return True

    return execute_query(
        query,
        values,
        many=True
    )


def get_writing_suggestions(document_id):
    query = """
        SELECT *
        FROM writing_suggestions
        WHERE document_id = %s
        ORDER BY id ASC
    """

    return execute_query(
        query,
        (document_id,),
        fetch=True
    ) or []


# ============================================================
# LIVE DOCUMENT FUNCTIONS
# ============================================================

def save_live_document(
    filename,
    file_path,
    total_words=0,
    user_id=None
):
    """
    Stores a live-editor document in the existing documents table.
    """

    return save_document(
        filename=filename,
        file_path=file_path,
        total_words=total_words,
        user_id=user_id
    )


def update_live_document(
    document_id,
    filename=None,
    file_path=None,
    total_words=None
):
    updates = []
    values = []

    if filename is not None:
        updates.append("filename = %s")
        values.append(filename)

    if file_path is not None:
        updates.append("file_path = %s")
        values.append(file_path)

    if total_words is not None:
        updates.append("total_words = %s")
        values.append(int(total_words))

    if not updates:
        return False

    values.append(document_id)

    query = f"""
        UPDATE documents
        SET {", ".join(updates)}
        WHERE id = %s
    """

    return execute_query(query, tuple(values))


def get_live_document(document_id):
    return get_document_by_id(document_id)


# ============================================================
# DASHBOARD STATISTICS
# ============================================================

def get_dashboard_statistics():
    query = """
        SELECT
            (SELECT COUNT(*) FROM documents)
                AS total_documents,

            (SELECT COUNT(*) FROM scans)
                AS total_scans,

            (SELECT COUNT(*)
             FROM scans
             WHERE scan_status = 'completed')
                AS completed_scans,

            (SELECT COUNT(*)
             FROM grammar_issues)
                AS total_grammar_issues,

            (SELECT AVG(plagiarism_score)
             FROM scans
             WHERE plagiarism_score IS NOT NULL)
                AS average_plagiarism_score
    """

    return execute_one(query) or {
        "total_documents": 0,
        "total_scans": 0,
        "completed_scans": 0,
        "total_grammar_issues": 0,
        "average_plagiarism_score": None
    }


# ============================================================
# DATABASE HEALTH CHECK
# ============================================================

def check_database_connection():
    connection = get_db_connection()

    if connection is None:
        return {
            "success": False,
            "message": "Database connection failed."
        }

    try:
        cursor = connection.cursor()
        cursor.execute("SELECT DATABASE()")

        result = cursor.fetchone()

        return {
            "success": True,
            "database": result[0] if result else None,
            "message": "Database connection successful."
        }

    except Error as exc:
        logger.exception("Database health check failed")

        return {
            "success": False,
            "message": str(exc)
        }

    finally:
        try:
            cursor.close()
        except Exception:
            pass

        if connection.is_connected():
            connection.close()


# ============================================================
# COMMAND LINE DATABASE CHECK
# ============================================================

if __name__ == "__main__":

    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s: %(message)s"
    )

    print("\n====================================")
    print("       WRITEGUARD DATABASE")
    print("====================================")

    connection = get_db_connection()

    if connection is None:
        print("Database connection: FAILED")

    else:
        print("Database connection: SUCCESS")

        cursor = None

        try:
            cursor = connection.cursor()
            cursor.execute("SHOW TABLES")

            tables = cursor.fetchall()

            print("\nExisting tables:")

            for table in tables:
                print("-", table[0])

        except Error as exc:
            print("Could not read tables:", exc)

        finally:
            if cursor:
                cursor.close()

            connection.close()

    print("====================================")
