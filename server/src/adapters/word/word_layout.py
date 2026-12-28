import re

from docx.document import Document
from docx.enum.section import WD_ORIENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu, Mm, Twips
from docx.table import Table

from src.adapters.exercises.structure import INSTRUCTION, PROBLEM
from src.domain.profiles import PageLayout


def apply_page_layout(document: Document, layout: PageLayout | None) -> None:
    if layout is None:
        return
    double_a5 = layout == "double_a5"
    landscape = layout in ("landscape", "double_a5", "a3_landscape")
    width, height = (297, 420) if layout.startswith("a3_") else (210, 297)
    if landscape:
        width, height = height, width
    for section in document.sections:
        section.orientation = WD_ORIENT.LANDSCAPE if landscape else WD_ORIENT.PORTRAIT
        section.page_width = Mm(width)
        section.page_height = Mm(height)
        # Discard inherited column widths when a layout is explicitly selected.
        columns = section._sectPr.find(qn("w:cols"))
        if columns is not None:
            section._sectPr.remove(columns)
        columns = OxmlElement("w:cols")
        columns.set(qn("w:num"), "2" if double_a5 else "1")
        if double_a5:
            section.left_margin = section.right_margin = Mm(12.7)
            section.gutter = Mm(0)
            columns.set(qn("w:space"), str(2 * section.left_margin.twips))
            columns.set(qn("w:equalWidth"), "1")
        section._sectPr.insert_element_before(
            columns,
            "w:formProt",
            "w:vAlign",
            "w:noEndnote",
            "w:titlePg",
            "w:textDirection",
            "w:bidi",
            "w:rtlGutter",
            "w:docGrid",
            "w:printerSettings",
            "w:sectPrChange",
        )


def content_width(section) -> Emu:
    width = section.page_width - section.left_margin - section.right_margin
    columns = section._sectPr.find(qn("w:cols"))
    if columns is not None and columns.get(qn("w:num")) == "2":
        width = (width - Twips(int(columns.get(qn("w:space"), "720")))) // 2
    return Emu(width)


def fit_native_content(document: Document, *, resize_tables: bool = True) -> None:
    # A DOCX can define different margins for each section of the selected format.
    width = min(content_width(section) for section in document.sections)
    for shape in document.inline_shapes:
        if shape.width > width:
            shape.height = Emu(round(shape.height * width / shape.width))
            shape.width = width
    if resize_tables:
        for table in document.tables:
            fit_table_width(table, width.twips)


def fit_table_width(table: Table, available: int) -> None:
    widths = [column.width.twips if column.width else 0 for column in table.columns]
    native_width = sum(widths)
    if available <= 0 or native_width <= available:
        return
    ratio = available / native_width
    for column, original in zip(table.columns, widths, strict=True):
        column.width = Twips(int(original * ratio))
    # Adjust widths once per cell, including merged cells.
    for cell_width in table._tbl.xpath("./w:tr/w:tc/w:tcPr/w:tcW"):
        if cell_width.get(qn("w:type")) == "dxa":
            cell_width.set(
                qn("w:w"), str(int(int(cell_width.get(qn("w:w"), "0")) * ratio))
            )
    table_width = table._tbl.tblPr.find(qn("w:tblW"))
    if table_width is not None:
        table_width.set(qn("w:type"), "dxa")
        table_width.set(qn("w:w"), str(available))


_NUMBERED = re.compile(r"^\s*\d{1,4}(?:[.)º°]|\s)\s*")


def exercise_starts(texts) -> tuple[int, ...]:
    """Recognize exercise headings and numbered instructions on text-only pages."""
    starts = []
    for index, value in enumerate(texts):
        text = value.strip()
        number = _NUMBERED.match(text)
        if PROBLEM.match(text) or (number and INSTRUCTION.match(text[number.end() :])):
            starts.append(index)
    return tuple(starts)


def limit_native_exercises(document: Document, maximum: int):
    paragraphs = document.paragraphs
    starts = exercise_starts(paragraph.text for paragraph in paragraphs)
    planned = []
    for index in starts[maximum::maximum]:
        paragraph = paragraphs[index]
        if paragraph.paragraph_format.page_break_before is not True:
            paragraph.paragraph_format.page_break_before = True
            planned.append((paragraph, False))
        if index:
            paragraphs[index - 1].paragraph_format.keep_with_next = False
    return planned
