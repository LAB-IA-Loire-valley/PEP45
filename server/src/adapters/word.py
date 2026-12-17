import re
from collections.abc import Callable, Iterable
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.document import Document as WordDocument
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.oxml.text.font import CT_RPr
from docx.parts.hdrftr import FooterPart, HeaderPart
from docx.shared import Emu, Mm, Pt, RGBColor
from docx.table import Table
from docx.text.hyperlink import Hyperlink
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from lxml.etree import XMLSyntaxError

from src.adapters.reading_aids import ReadingAnalysisUnavailable, apply_reading_aids
from src.adapters.word_arcs import clear_arc_marks
from src.adapters.word_colors import apply_grayscale_text
from src.adapters.word_emphasis import REVIEW_EMPHASIS, adapt_source_emphasis
from src.adapters.word_exercises import (
    ExerciseLayout,
    exercise_groups,
    mark_exercises,
    text_layout,
)
from src.adapters.word_layout import (
    apply_page_layout,
    content_width,
    exercise_starts,
    fit_native_content,
    limit_native_exercises,
)
from src.adapters.word_tables import REVIEW_TABLE, adapt_native_tables, adapt_table
from src.domain.ocr import OcrPage, OcrParagraph, OcrTable, OcrWord, SourceFigure
from src.domain.profiles import ProfileSettings

DOCX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)
MAX_EXPANDED_BYTES = 80 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 2_000
SCRIPT_FONTS = {
    "belle allure",
    "cursive standard",
    "cursive standard bold",
    "écolier",
    "écolier court",
    "écolier lignes",
    "script cole",
}


class InvalidDocument(ValueError):
    """The source document cannot be processed."""


class DocumentTooLarge(ValueError):
    """The source exceeds the import limit."""


class WordFormatter:
    def format(self, source: bytes, settings: ProfileSettings) -> bytes:
        try:
            with ZipFile(BytesIO(source)) as archive:
                entries = archive.infolist()
                if (
                    len(entries) > MAX_ARCHIVE_ENTRIES
                    or sum(entry.file_size for entry in entries) > MAX_EXPANDED_BYTES
                ):
                    raise DocumentTooLarge(
                        "Le contenu décompressé est trop volumineux."
                    )
                if any(entry.flag_bits & 1 for entry in entries):
                    raise InvalidDocument("Le document est chiffré.")
            document = Document(BytesIO(source))
        except (DocumentTooLarge, InvalidDocument):
            raise
        except (
            BadZipFile,
            KeyError,
            NotImplementedError,
            ValueError,
            XMLSyntaxError,
        ) as error:
            raise InvalidDocument(
                "Le contenu n’est pas un document DOCX lisible."
            ) from error

        return self.format_document(document, settings)

    def format_document(
        self, document: WordDocument, settings: ProfileSettings
    ) -> bytes:
        _apply_transcriber_note(document, None)
        apply_page_layout(document, settings.page_layout)
        if settings.max_exercises_per_page is not None:
            limit_native_exercises(document, settings.max_exercises_per_page)
        if settings.replaces_source_emphasis or settings.bold:
            adapt_source_emphasis(document, settings)
        self._apply_typography(document, settings)
        if settings.fit_tables or settings.table_border_width is not None:
            adapt_native_tables(document, settings)
        if settings.page_layout is not None:
            fit_native_content(document, resize_tables=not settings.fit_tables)
        return self._save_document(document, settings)

    def format_text_pages(
        self,
        pages: Iterable[tuple[str, ...] | OcrPage],
        settings: ProfileSettings,
        *,
        on_review: Callable[[int, str], None] | None = None,
    ) -> bytes:
        document = Document()
        section = document.sections[0]
        section.page_width = Mm(210)
        section.page_height = Mm(297)
        section.left_margin = Pt(36)
        section.right_margin = Pt(36)
        section.top_margin = Pt(36)
        section.bottom_margin = Pt(36)
        apply_page_layout(document, settings.page_layout)
        paginated = False
        check_emphasis = settings.replaces_source_emphasis or settings.bold
        tables = []
        exercise_layouts = []
        for page_index, lines in enumerate(pages):
            text_paragraphs = []
            previous = document.element.body.sectPr.getprevious()
            source_number = (
                lines.number if isinstance(lines, OcrPage) else page_index + 1
            )
            if isinstance(lines, OcrPage):
                paginated = paginated or bool(
                    lines.exercises
                    or settings.page_layout == "double_a5"
                    or lines.source_label
                    or settings.max_exercises_per_page
                )
                if paginated:
                    if page_index:
                        section = document.add_section(WD_SECTION.NEW_PAGE)
                    section.footer.is_linked_to_previous = False
                    footer = section.footer.paragraphs[0]
                    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                    footer.add_run(
                        f"Manuel {lines.source_label or lines.number}  •  Adaptation "
                    )
                    field = OxmlElement("w:fldSimple")
                    field.set(qn("w:instr"), "PAGE")
                    footer._p.append(field)
                    section.bottom_margin = Mm(23)
                if lines.paragraphs is not None:
                    page_tables = _append_structured_page(
                        document,
                        lines,
                        settings,
                        exercise_layouts,
                        new_page=page_index > 0 and not paginated,
                    )
                    tables.extend((source_number, table) for table in page_tables)
                else:
                    text_paragraphs = _append_ocr_content(
                        document,
                        lines,
                        new_page=page_index > 0 and not paginated,
                        maximum=settings.max_exercises_per_page,
                    )
            else:
                maximum = settings.max_exercises_per_page
                breaks = (
                    set(exercise_starts(lines)[maximum::maximum])
                    if maximum is not None
                    else set()
                )
                for line_index, line in enumerate(lines):
                    paragraph = document.add_paragraph(line)
                    text_paragraphs.append(paragraph)
                    if line_index in breaks or (page_index > 0 and line_index == 0):
                        paragraph.paragraph_format.page_break_before = True
            if text_paragraphs and (
                layout := text_layout(source_number, text_paragraphs)
            ):
                exercise_layouts.append(layout)
            if check_emphasis:
                elements = (
                    previous.itersiblings()
                    if previous is not None
                    else document.element.body
                )
                needs_review = adapt_source_emphasis(
                    document, settings, elements=elements, native_word=False
                )
                if needs_review and on_review is not None:
                    on_review(source_number, REVIEW_EMPHASIS)
        self._apply_typography(document, settings)
        replacements = {}
        for number, table in tables:
            previous, following = table._tbl.getprevious(), table._tbl.getnext()
            needs_review = adapt_table(table, section, settings, document)
            if table._tbl.getparent() is None:
                parts = []
                part = (
                    previous.getnext()
                    if previous is not None
                    else document.element.body[0]
                )
                while part is not following and part is not None:
                    parts.append(part)
                    part = part.getnext()
                replacements[table._tbl] = parts
            if needs_review and on_review is not None:
                on_review(number, REVIEW_TABLE)
        mark_exercises(document, exercise_layouts, replacements)
        return self._save_document(document, settings)

    @staticmethod
    def _apply_typography(document: WordDocument, settings: ProfileSettings) -> None:
        clear_arc_marks(document)
        _apply_transcriber_note(document, settings.transcriber_note)
        parts = [document.part]
        parts.extend(
            part
            for part in document.part.package.parts
            if isinstance(part, (HeaderPart, FooterPart))
        )
        for part in parts:
            for element in part.element.iter(qn("w:p")):
                paragraph = Paragraph(element, document)
                paragraph.paragraph_format.line_spacing = (
                    1 if element.xpath(".//w:drawing") else settings.line_spacing
                )
                if settings.grayscale:
                    for image in element.xpath(".//a:blip"):
                        image.append(OxmlElement("a:grayscl"))
                size = (
                    settings.heading_font_size
                    if settings.heading_font_size is not None
                    and paragraph.style.name == TITLE_STYLE
                    else settings.font_size
                )
                for item in paragraph.iter_inner_content():
                    runs = item.runs if isinstance(item, Hyperlink) else (item,)
                    for run in runs:
                        if not run.text:
                            continue
                        run.font.size = Pt(size)
                        if settings.bold:
                            run.bold = True
                        if settings.preserve_script and _uses_script(run, paragraph):
                            continue
                        run.font.name = settings.font
                        fonts = run._element.get_or_add_rPr().get_or_add_rFonts()
                        for attribute in ("asciiTheme", "hAnsiTheme"):
                            fonts.attrib.pop(qn(f"w:{attribute}"), None)
                        if settings.uppercase:
                            run.font.small_caps = False
                            run.font.all_caps = True
                        if settings.letter_spacing is not None:
                            _set_letter_spacing(run, settings.letter_spacing)

        if settings.grayscale:
            apply_grayscale_text(document, [part.element for part in parts])

    @staticmethod
    def _save_document(document: WordDocument, settings: ProfileSettings) -> bytes:
        try:
            apply_reading_aids(
                document,
                (Paragraph(p, document) for p in document.element.body.iter(qn("w:p"))),
                settings,
                _uses_script,
            )
        except ReadingAnalysisUnavailable as error:
            raise InvalidDocument(str(error)) from error
        output = BytesIO()
        document.save(output)
        return output.getvalue()


def _apply_transcriber_note(document: WordDocument, note: str | None) -> None:
    name = "Note du transcripteur"
    if name in document.styles:
        for paragraph in document.paragraphs:
            if paragraph.style.name == name:
                paragraph._p.getparent().remove(paragraph._p)
    if not note:
        return
    if name not in document.styles:
        style = document.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = document.styles["Normal"]
    heading = document.add_paragraph(style=name)
    heading.add_run(name).bold = True
    heading.paragraph_format.keep_with_next = True
    text = document.add_paragraph(note, style=name)
    document.element.body.insert(0, heading._p)
    heading._p.addnext(text._p)


TITLE_STYLE = "Titre de leçon"
SECTION_STYLE = "Rubrique d’adaptation"


def _append_structured_page(
    document: WordDocument,
    page: OcrPage,
    settings: ProfileSettings,
    exercise_layouts: list[ExerciseLayout],
    *,
    new_page: bool,
) -> list[Table]:
    maximum = settings.max_exercises_per_page
    black_title_banner = settings.black_title_banner
    tables = []
    if TITLE_STYLE not in document.styles:
        title = document.styles.add_style(TITLE_STYLE, WD_STYLE_TYPE.PARAGRAPH)
        title.base_style = document.styles["Heading 1"]
        title.font.color.rgb = RGBColor.from_string("FFFFFF")
        title.paragraph_format.space_before = Pt(0)
        section = document.styles.add_style(SECTION_STYLE, WD_STYLE_TYPE.PARAGRAPH)
        section.base_style = document.styles["Heading 2"]
        section.font.color.rgb = RGBColor.from_string("0070C0")
    styles = {"title": TITLE_STYLE, "section": SECTION_STYLE}
    previous = None
    groups = exercise_groups(page)
    joined = {i for exercise in groups for i in range(exercise.begin, exercise.end - 1)}
    blocks = page.paragraphs or ()
    detected = tuple(unit.begin for unit in groups)
    starts = set(detected)
    elements = []
    if maximum is not None and not detected:
        detected = exercise_starts(
            " ".join(word.text for word in block.words)
            if isinstance(block, OcrParagraph)
            else ""
            for block in blocks
        )
    if maximum is not None:
        breaks = set(detected[maximum::maximum])
    else:
        breaks = {
            group.begin
            for group in groups[1:]
            if isinstance(blocks[group.start], OcrParagraph)
            and blocks[group.start].role == "section"
        }
    for index, content in enumerate(blocks):
        force_break = index in breaks or (index == 0 and new_page)
        if isinstance(content, OcrTable):
            if force_break:
                document.add_paragraph().paragraph_format.page_break_before = True
            table = _append_table(document, content)
            tables.append(table)
            elements.append(table._tbl)
            previous = None
            continue
        if isinstance(content, SourceFigure):
            if previous is not None and index not in starts and not force_break:
                previous.paragraph_format.keep_with_next = True
            paragraph = document.add_paragraph()
            if force_break:
                paragraph.paragraph_format.page_break_before = True
            _append_picture(document, paragraph, content)
            if previous is not None and content.width_points <= 70:
                measure = re.search(
                    r"(rayon|diamètre)\s+(?:de\s+)?(\d+(?:[.,]\d+)?)\s*(cm|mm)\b",
                    previous.text,
                    re.I,
                )
                if measure:
                    amount = float(measure[2].replace(",", "."))
                    radius = (
                        amount
                        * (10 if measure[3].lower() == "cm" else 1)
                        / (2 if measure[1].lower() == "diamètre" else 1)
                    )
                    margin = Mm(min(95, radius + 5))
                    paragraph.paragraph_format.space_before = margin
                    paragraph.paragraph_format.space_after = margin
            paragraph.paragraph_format.keep_with_next = index in joined
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            elements.append(paragraph._p)
            previous = paragraph
            continue
        paragraph = document.add_paragraph(style=styles.get(content.role))
        elements.append(paragraph._p)
        previous = paragraph
        if page.exercises:
            paragraph.paragraph_format.keep_together = True
            paragraph.paragraph_format.keep_with_next = index in joined
        if force_break:
            paragraph.paragraph_format.page_break_before = True
        if content.role == "title":
            shading = OxmlElement("w:shd")
            shading.set(qn("w:fill"), "000000" if black_title_banner else "0070C0")
            paragraph._element.get_or_add_pPr().append(shading)
            if page.printed_number is not None:
                paragraph.add_run(f"{page.printed_number}. ")
        _append_words(paragraph, content.words)
        if black_title_banner and content.role == "title":
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for run in paragraph.runs:
                run.bold = True
                run.font.all_caps = True
    if groups:
        exercise_layouts.append(ExerciseLayout(page.number, blocks, elements, groups))
    return tables


def _append_table(document: WordDocument, source: OcrTable) -> Table:
    table = document.add_table(rows=len(source.cells), cols=len(source.column_widths))
    table.style = "Table Grid"
    table.autofit = False
    section = document.sections[-1]
    width = content_width(section)
    total = sum(source.column_widths)
    for column, source_width in zip(table.columns, source.column_widths, strict=True):
        column.width = Emu(round(width * source_width / total))
        for cell in column.cells:
            cell.width = column.width
    for index, (row, original) in enumerate(zip(table.rows, source.cells, strict=True)):
        properties = row._tr.get_or_add_trPr()
        properties.append(OxmlElement("w:cantSplit"))
        if index < source.header_rows < len(source.cells):
            properties.append(OxmlElement("w:tblHeader"))
        for cell, words in zip(row.cells, original, strict=True):
            line: list[OcrWord] = []
            paragraph = cell.paragraphs[0]
            for word in words:
                if (
                    line
                    and word.box
                    and line[-1].box
                    and word.box.top > line[-1].box.bottom
                ):
                    _append_words(paragraph, tuple(line))
                    paragraph.add_run().add_break()
                    line.clear()
                line.append(word)
            _append_words(paragraph, tuple(line))
    for top, left, bottom, right in source.merges:
        table.cell(top, left).merge(table.cell(bottom, right))
    return table


def _append_words(paragraph: Paragraph, words: tuple[OcrWord, ...]) -> None:
    for index, word in enumerate(words):
        if index:
            paragraph.add_run(" ")
        run = paragraph.add_run(word.text)
        if word.source_bold is not None:
            run.bold = word.source_bold
        if word.source_underline is not None:
            run.underline = word.source_underline
        if word.color is not None and paragraph.style.name != TITLE_STYLE:
            run.font.color.rgb = RGBColor.from_string(word.color)
        if word.uncertain:
            run.font.highlight_color = WD_COLOR_INDEX.YELLOW


def _append_ocr_content(
    document: WordDocument, page: OcrPage, *, new_page: bool, maximum: int | None = None
) -> list[Paragraph]:
    figures = iter(
        sorted(page.figures, key=lambda figure: (figure.box.top, figure.box.left))
    )
    next_figure = next(figures, None)
    previous: Paragraph | None = None
    paragraphs = []

    def add_paragraph() -> Paragraph:
        nonlocal previous
        paragraph = document.add_paragraph()
        if previous is None and new_page:
            paragraph.paragraph_format.page_break_before = True
        previous = paragraph
        paragraphs.append(paragraph)
        return paragraph

    def append_figure(figure: SourceFigure, *, followed_by_text: bool) -> None:
        if previous is not None:
            previous.paragraph_format.keep_with_next = True
        paragraph = add_paragraph()
        _append_picture(document, paragraph, figure)
        paragraph.paragraph_format.keep_with_next = followed_by_text

    breaks = (
        set(
            exercise_starts(" ".join(w.text for w in line) for line in page.lines)[
                maximum::maximum
            ]
        )
        if maximum is not None
        else set()
    )
    for index, words in enumerate(page.lines):
        line_top = min(
            (word.box.top for word in words if word.box is not None), default=-1
        )
        while next_figure is not None and next_figure.box.top < line_top:
            append_figure(next_figure, followed_by_text=True)
            next_figure = next(figures, None)
        if index in breaks and previous is not None:
            previous.paragraph_format.keep_with_next = False
        paragraph = add_paragraph()
        if index in breaks:
            paragraph.paragraph_format.page_break_before = True
        _append_words(paragraph, words)
    while next_figure is not None:
        append_figure(next_figure, followed_by_text=False)
        next_figure = next(figures, None)
    if previous is None:
        add_paragraph()
    return paragraphs


def _append_picture(
    document: WordDocument, paragraph: Paragraph, figure: SourceFigure
) -> None:
    section = document.sections[-1]
    picture_width = min(content_width(section), Pt(figure.width_points))
    paragraph.add_run().add_picture(BytesIO(figure.png), width=picture_width)


def _uses_script(run: Run, paragraph: Paragraph) -> bool:
    font = _latin_font(run._element.rPr)
    if font is not None:
        return font.casefold().strip() in SCRIPT_FONTS
    styles = [paragraph.style]
    if run._element.style:
        styles.insert(0, run.style)
    for style in styles:
        visited = set()
        while style is not None and style.style_id not in visited:
            font = _latin_font(style.element.rPr)
            if font is not None:
                return font.casefold().strip() in SCRIPT_FONTS
            visited.add(style.style_id)
            style = style.base_style
    return False


def _latin_font(properties: CT_RPr | None) -> str | None:
    if properties is None or properties.rFonts is None:
        return None
    fonts = properties.rFonts
    return (
        fonts.get(qn("w:asciiTheme"))
        or fonts.get(qn("w:ascii"))
        or fonts.get(qn("w:hAnsiTheme"))
        or fonts.get(qn("w:hAnsi"))
    )


def _set_letter_spacing(run: Run, points: int) -> None:
    properties = run._element.get_or_add_rPr()
    spacing = properties.find(qn("w:spacing"))
    if spacing is None:
        spacing = OxmlElement("w:spacing")
        properties.insert_element_before(
            spacing,
            "w:w",
            "w:kern",
            "w:position",
            "w:sz",
            "w:szCs",
            "w:highlight",
            "w:u",
            "w:effect",
            "w:bdr",
            "w:shd",
            "w:fitText",
            "w:vertAlign",
            "w:rtl",
            "w:cs",
            "w:em",
            "w:lang",
            "w:eastAsianLayout",
            "w:specVanish",
            "w:oMath",
            "w:rPrChange",
        )
    spacing.set(qn("w:val"), str(Pt(points).twips))
