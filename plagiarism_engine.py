
import re
import logging
import ipaddress
import socket

from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from pypdf import PdfReader
from docx import Document
from bs4 import BeautifulSoup
from ddgs import DDGS


logger = logging.getLogger("WriteGuard-Plagiarism")

BASE_DIR = Path(__file__).resolve().parent

DOCUMENTS_DIR = BASE_DIR / "documents"

DOCUMENTS_DIR.mkdir(
    parents=True,
    exist_ok=True
)

MAX_FILE_SIZE = 10 * 1024 * 1024

MAX_WEB_RESULTS = 8

DEFAULT_NGRAM = 8

REQUEST_TIMEOUT = 12

USER_AGENT = (
    "Mozilla/5.0 (compatible; WriteGuard/1.0)"
)


# =====================================================
# TEXT EXTRACTION
# =====================================================

def extract_text_from_file(file_path):

    path = Path(file_path).resolve()

    if not path.is_file():

        raise FileNotFoundError(
            "Document not found."
        )

    if path.stat().st_size > MAX_FILE_SIZE:

        raise ValueError(
            "Maximum file size is 10 MB."
        )

    extension = path.suffix.lower()

    if extension == ".txt":

        text = path.read_text(
            encoding="utf-8",
            errors="replace"
        )

    elif extension == ".pdf":

        reader = PdfReader(str(path))

        if reader.is_encrypted:

            raise ValueError(
                "Password-protected PDF is not supported."
            )

        pages = []

        for page in reader.pages:

            pages.append(
                page.extract_text() or ""
            )

        text = "\n".join(pages)

    elif extension == ".docx":

        document = Document(str(path))

        paragraphs = [
            paragraph.text
            for paragraph in document.paragraphs
        ]

        text = "\n".join(paragraphs)

        for table in document.tables:

            for row in table.rows:

                text += "\n" + " ".join(
                    cell.text
                    for cell in row.cells
                )

    else:

        raise ValueError(
            "Only PDF, TXT and DOCX are supported."
        )

    if not text.strip():

        raise ValueError(
            "No readable text found. Scanned PDFs may require OCR."
        )

    return text


# =====================================================
# TEXT NORMALIZATION
# =====================================================

def normalize_text(text):

    if not isinstance(text, str):
        return ""

    text = text.lower()

    text = re.sub(
        r"\s+",
        " ",
        text
    )

    text = re.sub(
        r"[^\w\s]",
        " ",
        text
    )

    return re.sub(
        r"\s+",
        " ",
        text
    ).strip()


def tokenize(text):

    return normalize_text(text).split()


# =====================================================
# SIMILARITY CALCULATION
# =====================================================

def get_ngrams(words, n=DEFAULT_NGRAM):

    if not words:
        return set()

    if len(words) < n:

        return {
            " ".join(words)
        }

    return {

        " ".join(
            words[index:index + n]
        )

        for index in range(
            len(words) - n + 1
        )

    }


def calculate_similarity(
    text1,
    text2,
    n=DEFAULT_NGRAM
):

    words1 = tokenize(text1)

    words2 = tokenize(text2)

    if not words1 or not words2:
        return 0.0

    grams1 = get_ngrams(
        words1,
        n
    )

    grams2 = get_ngrams(
        words2,
        n
    )

    if not grams1 or not grams2:
        return 0.0

    common = grams1.intersection(
        grams2
    )

    union = grams1.union(
        grams2
    )

    if not union:
        return 0.0

    score = (
        len(common) / len(union)
    ) * 100

    return round(
        score,
        2
    )


# =====================================================
# MATCHING PASSAGES
# =====================================================

def find_matching_passages(
    original_text,
    source_text,
    n=DEFAULT_NGRAM
):

    original_words = tokenize(
        original_text
    )

    source_words = tokenize(
        source_text
    )

    if (
        len(original_words) < n
        or len(source_words) < n
    ):

        return []

    source_ngrams = get_ngrams(
        source_words,
        n
    )

    passages = []

    for index in range(
        len(original_words) - n + 1
    ):

        phrase = original_words[
            index:index + n
        ]

        phrase_text = " ".join(
            phrase
        )

        if phrase_text in source_ngrams:

            passages.append({
                "text": phrase_text,
                "start_word": index,
                "end_word": index + n
            })

    unique = {}

    for passage in passages:

        unique[
            passage["text"]
        ] = passage

    return list(
        unique.values()
    )


# =====================================================
# INTERNAL DOCUMENT CHECK
# =====================================================

def check_internal_documents(
    current_file,
    document_text,
    current_document_id=None
):

    sources = []

    if not DOCUMENTS_DIR.exists():
        return sources

    for file_path in DOCUMENTS_DIR.iterdir():

        if not file_path.is_file():
            continue

        if current_file:

            try:

                if (
                    file_path.resolve()
                    == Path(current_file).resolve()
                ):
                    continue

            except Exception:
                pass

        try:

            source_text = extract_text_from_file(
                file_path
            )

            score = calculate_similarity(
                document_text,
                source_text
            )

            if score > 0:

                sources.append({

                    "title": file_path.name,

                    "url": None,

                    "similarity": score,

                    "source_type": "Internal Document",

                    "matched_passages": find_matching_passages(
                        document_text,
                        source_text
                    )

                })

        except Exception:

            logger.warning(
                "Could not process internal file: %s",
                file_path.name
            )

    return sorted(
        sources,
        key=lambda item: item["similarity"],
        reverse=True
    )


# =====================================================
# SAFE PUBLIC URL VALIDATION
# =====================================================

def is_safe_public_url(url):

    try:

        parsed = urlparse(url)

        if parsed.scheme not in (
            "http",
            "https"
        ):
            return False

        hostname = parsed.hostname

        if not hostname:
            return False

        if hostname.lower() in (
            "localhost",
            "localhost.localdomain"
        ):
            return False

        addresses = socket.getaddrinfo(
            hostname,
            None
        )

        if not addresses:
            return False

        for address in addresses:

            ip = ipaddress.ip_address(
                address[4][0]
            )

            if (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_reserved
                or ip.is_multicast
                or ip.is_unspecified
            ):

                return False

        return True

    except Exception:

        return False


# =====================================================
# FETCH WEB PAGE
# =====================================================

def fetch_webpage_text(url):

    if not is_safe_public_url(url):

        return ""

    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT
        }
    )

    try:

        with urlopen(
            request,
            timeout=REQUEST_TIMEOUT
        ) as response:

            final_url = response.geturl()

            if not is_safe_public_url(final_url):
                return ""

            content_type = response.headers.get(
                "Content-Type",
                ""
            ).lower()

            if (
                "text/html" not in content_type
                and "text/plain" not in content_type
            ):

                return ""

            html = response.read(
                1_000_000
            )

        soup = BeautifulSoup(
            html,
            "html.parser"
        )

        for tag in soup([
            "script",
            "style",
            "nav",
            "footer",
            "header",
            "noscript"
        ]):

            tag.decompose()

        return soup.get_text(
            separator=" ",
            strip=True
        )

    except Exception:

        logger.warning(
            "Could not fetch web page: %s",
            url
        )

        return ""


# =====================================================
# WEB SOURCE SEARCH
# =====================================================

def check_web_sources(
    document_text,
    max_results=MAX_WEB_RESULTS
):

    words = tokenize(
        document_text
    )

    if len(words) < 10:
        return []

    query = " ".join(
        words[:15]
    )

    sources = []

    try:

        with DDGS() as search:

            results = search.text(
                query,
                max_results=max_results
            )

            for item in results:

                url = (
                    item.get("href")
                    or item.get("url")
                )

                title = item.get(
                    "title",
                    "Web Source"
                )

                if not url:
                    continue

                if not is_safe_public_url(url):
                    continue

                source_text = fetch_webpage_text(
                    url
                )

                if not source_text:
                    continue

                score = calculate_similarity(
                    document_text,
                    source_text
                )

                if score <= 0:
                    continue

                sources.append({

                    "title": title,

                    "url": url,

                    "similarity": score,

                    "source_type": "Internet Source",

                    "matched_passages": find_matching_passages(
                        document_text,
                        source_text
                    )

                })

    except Exception:

        logger.exception(
            "Web source search failed"
        )

    return sorted(
        sources,
        key=lambda item: item["similarity"],
        reverse=True
    )


# =====================================================
# MAIN FREE PLAGIARISM CHECK
# =====================================================

def run_free_plagiarism_check(
    file_path,
    current_document_id=None,
    enable_web_search=True
):

    try:

        path = Path(file_path).resolve()

        document_text = extract_text_from_file(
            path
        )

        words = tokenize(
            document_text
        )

        internal_sources = check_internal_documents(
            path,
            document_text,
            current_document_id
        )

        web_sources = []

        if enable_web_search:

            web_sources = check_web_sources(
                document_text
            )

        all_sources = (
            internal_sources
            + web_sources
        )

        best_score = max(
            (
                source["similarity"]
                for source in all_sources
            ),
            default=0.0
        )

        matched_passages = []

        for source in all_sources:

            matched_passages.extend(
                source.get(
                    "matched_passages",
                    []
                )
            )

        return {

            "success": True,

            "method": "Free Web and Internal Similarity Check",

            "plagiarism_score": round(
                best_score,
                2
            ),

            "total_words": len(words),

            "sources": all_sources,

            "internal_sources": internal_sources,

            "web_sources": web_sources,

            "matched_passages": matched_passages,

            "is_official_copyleaks_score": False

        }

    except Exception as error:

        logger.exception(
            "Free plagiarism check failed"
        )

        return {

            "success": False,

            "error": str(error),

            "plagiarism_score": None,

            "total_words": 0,

            "sources": [],

            "internal_sources": [],

            "web_sources": [],

            "matched_passages": [],

            "is_official_copyleaks_score": False

        }
