
from pathlib import Path
from datetime import datetime
from xml.sax.saxutils import escape
import logging
import uuid

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import (
    getSampleStyleSheet,
    ParagraphStyle
)
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
    KeepTogether
)


logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
REPORT_FOLDER = BASE_DIR / "scan_results"


# =====================================================
# HELPERS
# =====================================================

def safe_text(value, default="Not Available"):

    if value is None or value == "":
        return default

    if isinstance(value, (dict, list)):
        return str(value)

    return str(value)


def safe_percentage(value):

    try:

        number = float(value)

        if number != number or number < 0 or number > 100:
            return "Not Available"

        return f"{number:.2f}%"

    except (ValueError, TypeError):

        return "Not Available"


def paragraph(value, style):

    return Paragraph(
        escape(safe_text(value)).replace("\n", "<br/>"),
        style
    )


# =====================================================
# STYLES
# =====================================================

def get_report_styles():

    styles = getSampleStyleSheet()

    styles.add(
        ParagraphStyle(
            name="WGReportTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=23,
            leading=28,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#243B80"),
            spaceAfter=5
        )
    )

    styles.add(
        ParagraphStyle(
            name="WGReportSubtitle",
            parent=styles["Normal"],
            fontSize=9,
            leading=13,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#64748b"),
            spaceAfter=20
        )
    )

    styles.add(
        ParagraphStyle(
            name="WGReportHeading",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=17,
            textColor=colors.HexColor("#243B80"),
            spaceBefore=13,
            spaceAfter=8
        )
    )

    styles.add(
        ParagraphStyle(
            name="WGReportBody",
            parent=styles["BodyText"],
            fontSize=9,
            leading=13,
            spaceAfter=6
        )
    )

    styles.add(
        ParagraphStyle(
            name="WGReportSmall",
            parent=styles["BodyText"],
            fontSize=7.5,
            leading=10,
            textColor=colors.HexColor("#64748b")
        )
    )

    styles.add(
        ParagraphStyle(
            name="WGReportCell",
            parent=styles["BodyText"],
            fontSize=8,
            leading=11,
            wordWrap="CJK"
        )
    )

    styles.add(
        ParagraphStyle(
            name="WGReportHeaderCell",
            parent=styles["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10,
            textColor=colors.white
        )
    )

    return styles


# =====================================================
# FOOTER
# =====================================================

def add_footer(canvas, document):

    canvas.saveState()

    canvas.setStrokeColor(
        colors.HexColor("#dbe3f0")
    )

    canvas.line(
        18 * mm,
        15 * mm,
        192 * mm,
        15 * mm
    )

    canvas.setFont(
        "Helvetica",
        8
    )

    canvas.setFillColor(
        colors.HexColor("#64748b")
    )

    canvas.drawString(
        18 * mm,
        10 * mm,
        "WriteGuard | Detailed Analysis Report"
    )

    canvas.drawRightString(
        192 * mm,
        10 * mm,
        f"Page {document.page}"
    )

    canvas.restoreState()


# =====================================================
# TABLE
# =====================================================

def create_table(data, widths=None):

    table = Table(
        data,
        colWidths=widths,
        repeatRows=1
    )

    table.setStyle(
        TableStyle([
            (
                "BACKGROUND",
                (0, 0),
                (-1, 0),
                colors.HexColor("#243B80")
            ),
            (
                "TEXTCOLOR",
                (0, 0),
                (-1, 0),
                colors.white
            ),
            (
                "GRID",
                (0, 0),
                (-1, -1),
                0.4,
                colors.HexColor("#dbe3f0")
            ),
            (
                "VALIGN",
                (0, 0),
                (-1, -1),
                "TOP"
            ),
            (
                "LEFTPADDING",
                (0, 0),
                (-1, -1),
                6
            ),
            (
                "RIGHTPADDING",
                (0, 0),
                (-1, -1),
                6
            ),
            (
                "TOPPADDING",
                (0, 0),
                (-1, -1),
                6
            ),
            (
                "BOTTOMPADDING",
                (0, 0),
                (-1, -1),
                6
            ),
            (
                "ROWBACKGROUNDS",
                (0, 1),
                (-1, -1),
                [
                    colors.white,
                    colors.HexColor("#f5f7fb")
                ]
            )
        ])
    )

    return table


# =====================================================
# GRAMMAR NORMALIZATION
# =====================================================

def normalize_grammar(issue):

    if not isinstance(issue, dict):

        return {
            "original": str(issue),
            "suggestion": "Not Available",
            "type": "Not Available",
            "explanation": "Not Available"
        }

    return {

        "original": safe_text(
            issue.get("original")
            or issue.get("original_text")
            or issue.get("text")
            or issue.get("context")
        ),

        "suggestion": safe_text(
            issue.get("suggestion")
            or issue.get("suggested_text")
            or issue.get("replacement")
        ),

        "type": safe_text(
            issue.get("category")
            or issue.get("issue_type")
            or issue.get("type")
        ),

        "explanation": safe_text(
            issue.get("message")
            or issue.get("explanation")
            or issue.get("description")
        )
    }


def add_grammar_section(story, styles, errors):

    story.append(
        Paragraph(
            "Grammar & Spelling Analysis",
            styles["WGReportHeading"]
        )
    )

    if not isinstance(errors, list) or not errors:

        story.append(
            Paragraph(
                "No grammar issues were returned, or the grammar service "
                "was unavailable. Please check the grammar service status.",
                styles["WGReportBody"]
            )
        )

        return

    data = [[
        paragraph("No.", styles["WGReportHeaderCell"]),
        paragraph("Original Text", styles["WGReportHeaderCell"]),
        paragraph("Suggested Text", styles["WGReportHeaderCell"]),
        paragraph("Type", styles["WGReportHeaderCell"]),
        paragraph("Explanation", styles["WGReportHeaderCell"])
    ]]

    for index, error in enumerate(errors, start=1):

        item = normalize_grammar(error)

        data.append([
            paragraph(index, styles["WGReportCell"]),
            paragraph(item["original"], styles["WGReportCell"]),
            paragraph(item["suggestion"], styles["WGReportCell"]),
            paragraph(item["type"], styles["WGReportCell"]),
            paragraph(item["explanation"], styles["WGReportCell"])
        ])

    story.append(
        create_table(
            data,
            widths=[
                10 * mm,
                35 * mm,
                35 * mm,
                27 * mm,
                65 * mm
            ]
        )
    )


# =====================================================
# SOURCE NORMALIZATION
# =====================================================

def normalize_source(source, source_type="Unknown"):

    if not isinstance(source, dict):

        return {
            "title": str(source),
            "url": "Not Available",
            "match": "Not Available",
            "type": source_type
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

    match = (
        source.get("similarity")
        or source.get("percentage")
        or source.get("matchPercentage")
        or source.get("score")
    )

    return {
        "title": safe_text(title),
        "url": safe_text(url),
        "match": safe_percentage(match),
        "type": safe_text(
            source.get("source_type"),
            source_type
        )
    }


def collect_sources(result):

    sources = []

    copyleaks_sources = result.get(
        "copyleaks_sources"
    )

    if not isinstance(copyleaks_sources, dict):

        copyleaks_sources = result.get(
            "sources",
            {}
        )

    if isinstance(copyleaks_sources, dict):

        for source_type, items in copyleaks_sources.items():

            if not isinstance(items, list):
                continue

            for item in items:

                sources.append(
                    normalize_source(
                        item,
                        source_type
                    )
                )

    elif isinstance(copyleaks_sources, list):

        for item in copyleaks_sources:

            sources.append(
                normalize_source(item)
            )

    free_result = result.get(
        "free_plagiarism"
    ) or {}

    free_sources = result.get(
        "free_sources",
        free_result.get("sources", [])
    )

    if isinstance(free_sources, list):

        for item in free_sources:

            sources.append(
                normalize_source(
                    item,
                    "Free Web Search"
                )
            )

    return sources


# =====================================================
# SOURCE SECTION
# =====================================================

def add_source_section(story, styles, result):

    story.append(
        Paragraph(
            "Matched Sources",
            styles["WGReportHeading"]
        )
    )

    sources = collect_sources(result)

    if not sources:

        story.append(
            Paragraph(
                "No source details are currently available. "
                "This is not proof of zero similarity.",
                styles["WGReportBody"]
            )
        )

        return

    data = [[
        paragraph("No.", styles["WGReportHeaderCell"]),
        paragraph("Source Title", styles["WGReportHeaderCell"]),
        paragraph("URL", styles["WGReportHeaderCell"]),
        paragraph("Match", styles["WGReportHeaderCell"]),
        paragraph("Source Type", styles["WGReportHeaderCell"])
    ]]

    for index, source in enumerate(sources, start=1):

        data.append([
            paragraph(index, styles["WGReportCell"]),
            paragraph(source["title"], styles["WGReportCell"]),
            paragraph(source["url"], styles["WGReportCell"]),
            paragraph(source["match"], styles["WGReportCell"]),
            paragraph(source["type"], styles["WGReportCell"])
        ])

    story.append(
        create_table(
            data,
            widths=[
                10 * mm,
                38 * mm,
                75 * mm,
                22 * mm,
                27 * mm
            ]
        )
    )


# =====================================================
# BUILD REPORT
# =====================================================

def build_report(result):

    styles = get_report_styles()

    story = []

    filename = result.get(
        "filename",
        "Not Available"
    )

    scan_id = result.get(
        "scan_id",
        "Not Available"
    )

    total_words = result.get(
        "total_words"
    )

    status = result.get(
        "status",
        "Not Available"
    )

    grammar = result.get("grammar") or {}

    errors = result.get(
        "grammar_issues",
        grammar.get("errors", [])
    )

    if not isinstance(errors, list):
        errors = []

    copyleaks_score = result.get(
        "plagiarism_score"
    )

    free_score = result.get(
        "free_plagiarism_score"
    )

    grammar_status = result.get(
        "grammar_service_status",
        grammar.get("service_status", "Unknown")
    )

    copyleaks_status = result.get(
        "copyleaks_status",
        "Unknown"
    )

    # Header

    story.append(
        Paragraph(
            "WriteGuard",
            styles["WGReportTitle"]
        )
    )

    story.append(
        Paragraph(
            "Detailed Document Analysis Report",
            styles["WGReportSubtitle"]
        )
    )

    # Document information

    story.append(
        Paragraph(
            "Document Information",
            styles["WGReportHeading"]
        )
    )

    info = [
        [
            paragraph("Field", styles["WGReportHeaderCell"]),
            paragraph("Value", styles["WGReportHeaderCell"])
        ],
        [
            paragraph("Filename", styles["WGReportCell"]),
            paragraph(filename, styles["WGReportCell"])
        ],
        [
            paragraph("Scan ID", styles["WGReportCell"]),
            paragraph(scan_id, styles["WGReportCell"])
        ],
        [
            paragraph("Total Words", styles["WGReportCell"]),
            paragraph(total_words, styles["WGReportCell"])
        ],
        [
            paragraph("Scan Status", styles["WGReportCell"]),
            paragraph(status, styles["WGReportCell"])
        ],
        [
            paragraph("Grammar Service", styles["WGReportCell"]),
            paragraph(grammar_status, styles["WGReportCell"])
        ],
        [
            paragraph("Copyleaks Status", styles["WGReportCell"]),
            paragraph(copyleaks_status, styles["WGReportCell"])
        ]
    ]

    story.append(
        create_table(
            info,
            widths=[
                65 * mm,
                107 * mm
            ]
        )
    )

    # Similarity

    story.append(
        Paragraph(
            "Similarity Analysis",
            styles["WGReportHeading"]
        )
    )

    similarity = [
        [
            paragraph("Analysis Method", styles["WGReportHeaderCell"]),
            paragraph("Score", styles["WGReportHeaderCell"])
        ],
        [
            paragraph("Copyleaks", styles["WGReportCell"]),
            paragraph(
                safe_percentage(copyleaks_score),
                styles["WGReportCell"]
            )
        ],
        [
            paragraph("WriteGuard Free Engine", styles["WGReportCell"]),
            paragraph(
                safe_percentage(free_score),
                styles["WGReportCell"]
            )
        ]
    ]

    story.append(
        create_table(
            similarity,
            widths=[
                85 * mm,
                87 * mm
            ]
        )
    )

    story.append(
        Spacer(1, 8)
    )

    story.append(
        Paragraph(
            "The two similarity scores are produced by different analysis "
            "methods and must not be treated as equivalent. Not Available "
            "means that a score was not returned.",
            styles["WGReportSmall"]
        )
    )

    # Grammar

    add_grammar_section(
        story,
        styles,
        errors
    )

    # Sources

    add_source_section(
        story,
        styles,
        result
    )

    # Disclaimer

    story.append(
        Paragraph(
            "Important Notes",
            styles["WGReportHeading"]
        )
    )

    notes = [
        "Only returned service data is displayed in this report.",
        "Missing scores and source details are not replaced with invented values.",
        "A source URL alone does not identify the exact matching text position.",
        "AI detection is not included unless a separate AI detection provider is configured.",
        "Scanned PDFs may require OCR before text-based analysis."
    ]

    for note in notes:

        story.append(
            Paragraph(
                "• " + escape(note),
                styles["WGReportBody"]
            )
        )

    story.append(
        Spacer(1, 12)
    )

    story.append(
        Paragraph(
            "Generated on: "
            + datetime.now().strftime(
                "%d %B %Y, %I:%M %p"
            ),
            styles["WGReportSmall"]
        )
    )

    return story


# =====================================================
# MAIN FUNCTION USED BY APP.PY
# =====================================================

def create_detailed_report(result):

    if not isinstance(result, dict):

        raise ValueError(
            "Report data must be a dictionary."
        )

    REPORT_FOLDER.mkdir(
        parents=True,
        exist_ok=True
    )

    scan_id = (
        result.get("scan_id")
        or uuid.uuid4().hex
    )

    safe_id = "".join(
        char
        for char in str(scan_id)
        if char.isalnum() or char in ("-", "_")
    )

    if not safe_id:
        safe_id = uuid.uuid4().hex

    filename = (
        f"WriteGuard_Detailed_Report_{safe_id}.pdf"
    )

    output_path = REPORT_FOLDER / filename

    styles = get_report_styles()

    story = build_report(result)

    document = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=22 * mm,
        title="WriteGuard Detailed Report",
        author="WriteGuard"
    )

    try:

        document.build(
            story,
            onFirstPage=add_footer,
            onLaterPages=add_footer
        )

        if not output_path.is_file():

            raise RuntimeError(
                "PDF file was not created."
            )

        if output_path.stat().st_size == 0:

            raise RuntimeError(
                "Generated PDF is empty."
            )

        return str(output_path)

    except Exception:

        logger.exception(
            "Detailed PDF report generation failed"
        )

        output_path.unlink(missing_ok=True)

        raise
