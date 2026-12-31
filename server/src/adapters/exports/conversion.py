"""Format conversion, without a profile or the instruction rewriting model."""

from io import BytesIO

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.shared import Mm, Pt
from pypdf import PdfReader

from src.adapters.dtbook.dtbook_export import export_dtbook
from src.adapters.dtbook.reader import read_dtbook
from src.adapters.exports.powerpoint import export_powerpoint
from src.adapters.pdf.ocr import open_pdf_ocr
from src.adapters.pdf.pdf_text import iter_pdf_pages
from src.adapters.review.document import render_document
from src.adapters.word.formatter import (
    InvalidDocument,
    _append_ocr_content,
    _append_picture,
    _append_table,
    _append_words,
    read_word,
)
from src.adapters.word.word_exercises import (
    ExerciseLayout,
    exercise_groups,
    mark_exercises,
)
from src.adapters.word.word_layout import fit_native_content
from src.adapters.word.word_pagination import mark_source_pages
from src.domain.jobs import SourceFormat, TargetFormat
from src.domain.ocr import OcrError, OcrPage, OcrTable, SourceFigure


def _append_blocks(document, page, layouts):
    elements = []
    for block in page.paragraphs:
        if isinstance(block, OcrTable):
            elements.append(_append_table(document, block, None)._tbl)
            continue
        paragraph = document.add_paragraph()
        if isinstance(block, SourceFigure):
            _append_picture(document, paragraph, block)
        else:
            if block.role in ("title", "section"):
                paragraph.style = "Heading 1" if block.role == "title" else "Heading 2"
            _append_words(paragraph, block.words, None)
        elements.append(paragraph._p)
    if groups := exercise_groups(page):
        layouts.append(ExerciseLayout(page.number, page.paragraphs, elements, groups))


def _pdf_document(source, read_surya, review_layout, progress, alerts, on_page_start):
    document = Document()
    layouts = []
    bounds = []
    with (
        source.open("rb") as stream,
        open_pdf_ocr(
            source,
            read_surya=read_surya,
            review_layout=review_layout,
            positioned=True,
            report_stage=progress,
            allow_fallback=False,
        ) as recognize,
    ):

        def visual(number):
            if read_surya is None or review_layout is None:
                raise OcrError(
                    "La lecture de cette page nécessite Surya et Qwen Vision."
                )
            return recognize(number)

        def page_size(width, height):
            section = document.add_section() if bounds else document.sections[0]
            landscape = width > height
            section.orientation = (
                WD_ORIENT.LANDSCAPE if landscape else WD_ORIENT.PORTRAIT
            )
            section.page_width = Mm(297 if landscape else 210)
            section.page_height = Mm(210 if landscape else 297)
            section.left_margin = section.right_margin = Pt(36)
            section.top_margin = section.bottom_margin = Pt(36)

        pages = iter_pdf_pages(
            stream,
            recognize=visual,
            detect_columns=True,
            on_page_size=page_size,
            on_page_start=on_page_start,
        )
        for number, page in enumerate(pages, 1):
            progress("composition", number)
            previous = document.element.body.sectPr.getprevious()
            if isinstance(page, OcrPage):
                if page.needs_layout_review:
                    alerts.append(f"Page {number} à vérifier après reconnaissance.")
                alerts.extend(f"Page {number} · {message}" for message in page.alerts)
                if page.paragraphs:
                    _append_blocks(document, page, layouts)
                else:
                    _append_ocr_content(
                        document, page, None, maximum=None, planned_breaks=[]
                    )
            else:
                for line in page:
                    document.add_paragraph(line)
            if previous is document.element.body.sectPr.getprevious():
                document.add_paragraph()
            first = (
                previous.getnext() if previous is not None else document.element.body[0]
            )
            bounds.append((number, first, document.element.body.sectPr.getprevious()))
    progress("composition", completed_pages=len(bounds))
    mark_source_pages(document, bounds, {})
    mark_exercises(document, layouts, {})
    fit_native_content(document)
    return document


def convert(claim, files, progress, *, read_surya, review_layout, on_page_start):
    source = files.source_path(claim.id, claim.source_format)
    result = files.result_path(claim.id, claim.claim_id)
    alerts = []
    if claim.source_format is SourceFormat.PDF and claim.target is TargetFormat.PDF:
        with source.open("rb") as stream:
            pdf = PdfReader(stream)
            if pdf.is_encrypted or not pdf.pages:
                raise InvalidDocument("Le PDF est chiffré ou vide.")
            stream.seek(0)
            files._write(result.with_suffix(".pdf"), stream)
        return
    if claim.source_format is SourceFormat.PDF:
        document = _pdf_document(
            source, read_surya, review_layout, progress, alerts, on_page_start
        )
    elif claim.source_format is SourceFormat.XML:
        document = read_dtbook(source.read_bytes())
        fit_native_content(document)
    else:
        document = read_word(source.read_bytes())
    if claim.source_format is not SourceFormat.PDF:
        progress("composition")
    if claim.target is TargetFormat.PPTX:
        content, overflow = export_powerpoint(document)
        if overflow:
            alerts.append(
                "Débordement à vérifier sur les diapositives "
                + ", ".join(map(str, overflow))
                + "."
            )
        files._write(result.with_suffix(".pptx"), content)
    elif claim.target is TargetFormat.XML:
        extension, content = export_dtbook(document)
        files._write(result.with_suffix("." + extension), content)
    else:
        output = BytesIO()
        document.save(output)
        files.write_result(claim.id, claim.claim_id, output.getvalue())
        if claim.target is TargetFormat.PDF:
            progress("preview")
            pages, warning = render_document(result, None)
            if not pages:
                raise InvalidDocument(
                    "La conversion PDF nécessite un rendu LibreOffice disponible."
                )
            if warning:
                alerts.append(warning)
    if alerts:
        files.write_review_alerts(claim.id, claim.claim_id, tuple(alerts))
