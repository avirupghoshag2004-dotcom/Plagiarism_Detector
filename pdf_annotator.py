
from pathlib import Path
from datetime import datetime
from xml.sax.saxutils import escape
import logging
import os
import tempfile

from pypdf import PdfReader, PdfWriter

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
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


# =====================================================
# GENERAL HELPERS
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

        if number != number:
            return "Not Available"

        if number < 0 or number > 100:
            return "Not Available"

        return f"{number:.2f}%"

    except (ValueError, TypeError):

        return "Not Available"


def make_paragraph(value, style):

    return Paragraph(
        escape(safe_text(value)).replace("\n", "<br/>"),
        style
    )


def get_styles():

    styles = getSampleStyleSheet()

    styles.add(
        ParagraphStyle(
            name="WGTitle",
            parent=styles["Title"],
            fontName="Helvetica-Bold",
            fontSize=22,
            leading=28,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#243B80"),
            spaceAfter=8
        )
    )

    styles.add(
        ParagraphStyle(
            name="WGSubtitle",
            parent=styles["Normal"],
            fontSize=9,
            leading=13,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#64748b"),
            spaceAfter=18
        )
    )

    styles.add(
        ParagraphStyle(
            name="WGHeading",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=17,
            textColor=colors.HexColor("#243B80"),
            spaceBefore=12,
            spaceAfter=8
        )
    )

    styles.add(
        ParagraphStyle(
            name="WGBody",
            parent=styles["BodyText"],
            fontSize=9,
            leading=13,
            spaceAfter=5
        )
    )

    styles.add(
        ParagraphStyle(
            name="WGSmall",
            parent=styles["BodyText"],
            fontSize=7.5,
            leading=10,
            textColor=colors.HexColor("#475569")
        )
    )

    styles.add(
        ParagraphStyle(
            name="WGCell",
            parent=styles["BodyText"],
            fontSize=8,
            leading=11,
            wordWrap="CJK"
        )
    )

    styles.add(
        ParagraphStyle(
            name="WGCellHeader",
            parent=styles["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10,
            textColor=colors.white
        )
    )

    return styles


# =====================================================
# PAGE FOOTER
# =====================================================

def draw_footer(canvas, document):

    canvas.saveState()

    page_number = canvas.getPageNumber()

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
        "WriteGuard - Document Analysis Report"
    )

    canvas.drawRightString(
        192 * mm,
        10 * mm,
        f"Page {page_number}"
    )

    canvas.restoreState()


# =====================================================
# REPORT TABLE
# =====================================================

def make_table(data, widths=None):

    table = Table(
        data,
        colWidths=widths,
        repeatRows=1,
        hAlign="LEFT"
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
# GRAMMAR ISSUES
# =====================================================

def normalize_grammar_issue(issue):

    if not isinstance(issue, dict):

        return {
            "original": str(issue),
            "suggestion": "Not Available",
            "category": "Not Available",
            "message": "Not Available"
        }

    original = (
        issue.get("original")
        or issue.get("original_text")
        or issue.get("text")
        or issue.get("context")
    )

    suggestion = (
        issue.get("suggestion")
        or issue.get("suggested_text")
        or issue.get("replacement")
    )

    category = (
        issue.get("category")
        or issue.get("issue_type")
        or issue.get("type")
    )

    message = (
        issue.get("message")
        or issue.get("explanation")
        or issue.get("description")
    )

    return {
        "original": safe_text(original),
        "suggestion": safe_text(suggestion),
        "category": safe_text(category),
        "message": safe_text(message)
    }


def add_grammar_section(story, errors, styles):

    story.append(
        Paragraph(
            "Grammar & Spelling Analysis",
            styles["WGHeading"]
        )
    )

    if not isinstance(errors, list) or not errors:

        story.append(
            Paragraph(
                "No grammar issues were returned by the grammar service, "
                "or the service was unavailable.",
                styles["WGBody"]
            )
        )

        return

    table_data = [[
        make_paragraph("No.", styles["WGCellHeader"]),
        make_paragraph("Original Text", styles["WGCellHeader"]),
        make_paragraph("Suggested Text", styles["WGCellHeader"]),
        make_paragraph("Issue Type", styles["WGCellHeader"]),
        make_paragraph("Explanation", styles["WGCellHeader"])
    ]]

    for index, issue in enumerate(errors, start=1):

        item = normalize_grammar_issue(issue)

        table_data.append([
            make_paragraph(str(index), styles["WGCell"]),
            make_paragraph(item["original"], styles["WGCell"]),
            make_paragraph(item["suggestion"], styles["WGCell"]),
            make_paragraph(item["category"], styles["WGCell"]),
            make_paragraph(item["message"], styles["WGCell"])
        ])

    story.append(
        make_table(
            table_data,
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
            "similarity": "Not Available",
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

    similarity = (
        source.get("similarity")
        or source.get("percentage")
        or source.get("matchPercentage")
        or source.get("score")
    )

    return {
        "title": safe_text(title),
        "url": safe_text(url),
        "similarity": safe_percentage(similarity),
        "type": safe_text(
            source.get("source_type"),
            source_type
        )
    }


def collect_sources(plagiarism):

    sources = []

    copyleaks_sources = plagiarism.get(
        "sources",
        []
    )

    if isinstance(copyleaks_sources, dict):

        for source_type, source_list in copyleaks_sources.items():

            if not isinstance(source_list, list):
                continue

            for source in source_list:

                sources.append(
                    normalize_source(
                        source,
                        source_type
                    )
                )

    elif isinstance(copyleaks_sources, list):

        for source in copyleaks_sources:

            sources.append(
                normalize_source(source)
            )

    free_result = plagiarism.get(
        "free_plagiarism"
    ) or {}

    free_sources = free_result.get(
        "sources",
        []
    )

    if isinstance(free_sources, list):

        for source in free_sources:

            sources.append(
                normalize_source(
                    source,
                    "Free Web Search"
                )
            )

    return sources


# =====================================================
# SOURCE SECTION
# =====================================================

def add_source_section(story, plagiarism, styles):

    story.append(
        Paragraph(
            "Matched Sources",
            styles["WGHeading"]
        )
    )

    sources = collect_sources(plagiarism)

    if not sources:

        story.append(
            Paragraph(
                "No source details are available. "
                "This does not mean that the document has zero similarity.",
                styles["WGBody"]
            )
        )

        return

    table_data = [[
        make_paragraph("No.", styles["WGCellHeader"]),
        make_paragraph("Source", styles["WGCellHeader"]),
        make_paragraph("URL", styles["WGCellHeader"]),
        make_paragraph("Match", styles["WGCellHeader"]),
        make_paragraph("Source Type", styles["WGCellHeader"])
    ]]

    for index, source in enumerate(sources, start=1):

        table_data.append([
            make_paragraph(str(index), styles["WGCell"]),
            make_paragraph(source["title"], styles["WGCell"]),
            make_paragraph(source["url"], styles["WGCell"]),
            make_paragraph(source["similarity"], styles["WGCell"]),
            make_paragraph(source["type"], styles["WGCell"])
        ])

    story.append(
        make_table(
            table_data,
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
# MAIN REPORT CONTENT
# =====================================================

def build_report_content(
    story,
    styles,
    errors,
    plagiarism
):

    story.append(
        Paragraph(
            "WriteGuard",
            styles["WGTitle"]
        )
    )

    story.append(
        Paragraph(
            "Complete Document Analysis Report",
            styles["WGSubtitle"]
        )
    )

    story.append(
        Paragraph(
            "Analysis Summary",
            styles["WGHeading"]
        )
    )

    official_score = plagiarism.get(
        "plagiarism_score"
    )

    free_score = plagiarism.get(
        "free_plagiarism_score"
    )

    total_words = plagiarism.get(
        "total_words"
    )

    scan_status = plagiarism.get(
        "status"
    )

    summary_data = [
        [
            make_paragraph("Metric", styles["WGCellHeader"]),
            make_paragraph("Result", styles["WGCellHeader"])
        ],
        [
            make_paragraph("Analysis Status", styles["WGCell"]),
            make_paragraph(scan_status, styles["WGCell"])
        ],
        [
            make_paragraph("Total Words", styles["WGCell"]),
            make_paragraph(total_words, styles["WGCell"])
        ],
        [
            make_paragraph("Copyleaks Similarity Score", styles["WGCell"]),
            make_paragraph(
                safe_percentage(official_score),
                styles["WGCell"]
            )
        ],
        [
            make_paragraph("WriteGuard Free Similarity Score", styles["WGCell"]),
            make_paragraph(
                safe_percentage(free_score),
                styles["WGCell"]
            )
        ],
        [
            make_paragraph("Grammar Issues", styles["WGCell"]),
            make_paragraph(
                len(errors) if isinstance(errors, list) else 0,
                styles["WGCell"]
            )
        ]
    ]

    story.append(
        make_table(
            summary_data,
            widths=[
                85 * mm,
                85 * mm
            ]
        )
    )

    story.append(
        Spacer(1, 10)
    )

    story.append(
        Paragraph(
            "Score Information",
            styles["WGHeading"]
        )
    )

    story.append(
        Paragraph(
            "Copyleaks and WriteGuard Free are separate analysis methods. "
            "Their scores are not interchangeable. A missing score is shown "
            "as Not Available rather than being treated as zero.",
            styles["WGBody"]
        )
    )

    story.append(
        Paragraph(
            "Original Document Information",
            styles["WGHeading"]
        )
    )

    story.append(
        Paragraph(
            "The original PDF pages are retained in this combined report. "
            "The following pages contain the analysis information available "
            "to WriteGuard.",
            styles["WGBody"]
        )
    )

    story.append(
        PageBreak()
    )

    add_grammar_section(
        story,
        errors,
        styles
    )

    story.append(
        Spacer(1, 12)
    )

    add_source_section(
        story,
        plagiarism,
        styles
    )

    story.append(
        Spacer(1, 16)
    )

    story.append(
        Paragraph(
            "Report Disclaimer",
            styles["WGHeading"]
        )
    )

    story.append(
        Paragraph(
            "This report displays the results returned by the configured "
            "analysis services. WriteGuard does not invent missing matches, "
            "source URLs, similarity percentages, or grammar findings. "
            "A source list alone does not establish the exact location of "
            "a matching passage in the original document.",
            styles["WGSmall"]
        )
    )

    story.append(
        Spacer(1, 12)
    )

    story.append(
        Paragraph(
            "Generated: " + datetime.now().strftime(
                "%d %B %Y, %I:%M %p"
            ),
            styles["WGSmall"]
        )
    )


# =====================================================
# GENERATE REPORT PDF
# =====================================================

def create_report_pdf(
    output_path,
    errors=None,
    plagiarism=None
):

    errors = errors or []
    plagiarism = plagiarism or {}

    output_path = Path(output_path)

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    styles = get_styles()

    document = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=22 * mm,
        title="WriteGuard Analysis Report",
        author="WriteGuard"
    )

    story = []

    build_report_content(
        story,
        styles,
        errors,
        plagiarism
    )

    document.build(
        story,
        onFirstPage=draw_footer,
        onLaterPages=draw_footer
    )

    return output_path


# =====================================================
# APPEND REPORT TO ORIGINAL PDF
# =====================================================

def create_annotated_report(
    input_pdf,
    output_pdf,
    errors=None,
    plagiarism=None
):

    input_pdf = Path(input_pdf)
    output_pdf = Path(output_pdf)

    errors = errors or []
    plagiarism = plagiarism or {}

    if not input_pdf.is_file():

        return {
            "success": False,
            "path": None,
            "error": "Original PDF file not found."
        }

    if input_pdf.suffix.lower() != ".pdf":

        return {
            "success": False,
            "path": None,
            "error": "Input file must be a PDF."
        }

    output_pdf.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temporary_report = None
    temporary_output = None

    try:

        # Validate original PDF

        original_reader = PdfReader(
            str(input_pdf)
        )

        if original_reader.is_encrypted:

            return {
                "success": False,
                "path": None,
                "error": "Encrypted PDFs are not supported."
            }

        if len(original_reader.pages) == 0:

            return {
                "success": False,
                "path": None,
                "error": "Original PDF contains no pages."
            }

        # Create analysis report PDF

        report_file = tempfile.NamedTemporaryFile(
            suffix=".pdf",
            delete=False
        )

        temporary_report = Path(
            report_file.name
        )

        report_file.close()

        create_report_pdf(
            temporary_report,
            errors=errors,
            plagiarism=plagiarism
        )

        # Merge original PDF + report PDF

        writer = PdfWriter()

        for page in original_reader.pages:

            writer.add_page(page)

        report_reader = PdfReader(
            str(temporary_report)
        )

        for page in report_reader.pages:

            writer.add_page(page)

        # Preserve metadata where possible

        metadata = original_reader.metadata

        if metadata:

            writer.add_metadata({
                "/Title": "WriteGuard Complete Analysis Report",
                "/Author": "WriteGuard",
                "/Subject": "Document Analysis",
                "/Creator": "WriteGuard"
            })

        output_temp = output_pdf.with_name(
            output_pdf.stem + ".tmp.pdf"
        )

        temporary_output = output_temp

        with open(
            output_temp,
            "wb"
        ) as output_file:

            writer.write(output_file)

        os.replace(
            output_temp,
            output_pdf
        )

        return {
            "success": True,
            "path": str(output_pdf),
            "error": None,
            "original_pages": len(original_reader.pages),
            "report_pages": len(report_reader.pages),
            "total_pages": len(writer.pages)
        }

    except Exception as error:

        logger.exception(
            "Could not create combined PDF report"
        )

        if temporary_output:

            try:
                temporary_output.unlink(missing_ok=True)
            except Exception:
                pass

        return {
            "success": False,
            "path": None,
            "error": str(error)
        }

    finally:

        if temporary_report:

            try:
                temporary_report.unlink(missing_ok=True)
            except Exception:
                pass
