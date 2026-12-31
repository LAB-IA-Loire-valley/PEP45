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

from src.adapters.ai.ollama_layout import _box
from src.adapters.exercises.structure import PROBLEM
from src.adapters.exercises.visual_supports import visual_rows
from src.adapters.reading.fonts import measurement_font
from src.adapters.reading.reading_aids import (
    ReadingAnalysisUnavailable,
    apply_reading_aids,
)
from src.adapters.reading.source_reading import script_family
from src.adapters.word.word_arcs import clear_arc_marks
from src.adapters.word.word_colors import apply_grayscale_text
from src.adapters.word.word_emphasis import REVIEW_EMPHASIS, adapt_source_emphasis
from src.adapters.word.word_exercises import (
    ExerciseLayout,
    exercise_groups,
    mark_exercises,
    mark_native_exercise_starts,
    mark_planned_breaks,
    text_layout,
)
from src.adapters.word.word_layout import (
    apply_page_layout,
    content_width,
    exercise_starts,
    fit_native_content,
    limit_native_exercises,
)
from src.adapters.word.word_pagination import mark_source_pages
from src.adapters.word.word_reading_ink import (
    clear_generated_ink,
    clear_generated_phoneme_styles,
)
from src.adapters.word.word_tables import REVIEW_TABLE, adapt_native_tables, adapt_table
from src.adapters.word.workspaces import reserve_workspaces
from src.domain.ocr import OcrPage, OcrParagraph, OcrTable, OcrWord, SourceFigure
from src.domain.profiles import ProfileSettings

DOCX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)
MAX_EXPANDED_BYTES = 80 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 2_000


class InvalidDocument(ValueError):
    """The source document cannot be processed."""


class DocumentTooLarge(ValueError):
    """The source exceeds the import limit."""


def read_word(source: bytes) -> WordDocument:
    try:
        with ZipFile(BytesIO(source)) as archive:
            entries = archive.infolist()
            if (
                len(entries) > MAX_ARCHIVE_ENTRIES
                or sum(entry.file_size for entry in entries) > MAX_EXPANDED_BYTES
            ):
                raise DocumentTooLarge("Le contenu décompressé est trop volumineux.")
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

    return document


class WordFormatter:
    def format(self, source: bytes, settings: ProfileSettings) -> bytes:
        return self.format_document(read_word(source), settings)

    def format_document(
        self, document: WordDocument, settings: ProfileSettings
    ) -> bytes:
        clear_generated_ink(document)
        clear_generated_phoneme_styles(document)
        _apply_transcriber_note(document, None)
        apply_page_layout(document, settings.page_layout)
        if settings.max_exercises_per_page is not None:
            mark_native_exercise_starts(document)
            mark_planned_breaks(
                document,
                limit_native_exercises(document, settings.max_exercises_per_page),
            )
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
        _create_pedagogical_styles(document, settings)
        check_emphasis = settings.replaces_source_emphasis or settings.bold
        tables = []
        exercise_layouts = []
        source_bounds = []
        planned_breaks = []
        body = document.element.body
        for page_index, page in enumerate(pages):
            if not isinstance(page, OcrPage):
                page = OcrPage(
                    page_index + 1, tuple((OcrWord(line, False),) for line in page)
                )
            if page_index:
                section = document.add_section(WD_SECTION.NEW_PAGE)
            section.footer.is_linked_to_previous = False
            footer = section.footer.paragraphs[0]
            footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            label = (
                f"Manuel {page.source_label}"
                if page.source_label
                else f"Source PDF {page.number}"
            )
            footer.add_run(f"{label}  •  Adaptation ")
            field = OxmlElement("w:fldSimple")
            field.set(qn("w:instr"), "PAGE")
            footer._p.append(field)
            section.bottom_margin = Mm(23)
            previous = body.sectPr.getprevious()
            if page.paragraphs:
                page_tables = _append_structured_page(
                    document,
                    page,
                    settings,
                    exercise_layouts,
                    planned_breaks,
                )
                tables.extend((page.number, table) for table in page_tables)
            else:
                text_paragraphs = _append_ocr_content(
                    document,
                    page,
                    settings,
                    maximum=settings.max_exercises_per_page,
                    planned_breaks=planned_breaks,
                )
                if layout := text_layout(page.number, text_paragraphs):
                    exercise_layouts.append(layout)
                    for group in layout.groups:
                        opening = text_paragraphs[group.start]
                        opening.style = (
                            EXERCISE_STYLE
                            if PROBLEM.match(opening.text)
                            else STATEMENT_STYLE
                        )
                        for paragraph in text_paragraphs[group.start + 1 : group.end]:
                            if paragraph.text.rstrip().endswith("?"):
                                paragraph.style = QUESTION_STYLE
            first = previous.getnext() if previous is not None else body[0]
            source_bounds.append((page.number, first, body.sectPr.getprevious()))
            if check_emphasis:
                elements = previous.itersiblings() if previous is not None else body
                needs_review = adapt_source_emphasis(
                    document, settings, elements=elements, native_word=False
                )
                if needs_review and on_review is not None:
                    on_review(page.number, REVIEW_EMPHASIS)
        self._apply_typography(document, settings, pedagogical_styles=True)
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
        reserve_workspaces(document, exercise_layouts, settings, on_review)
        mark_exercises(document, exercise_layouts, replacements)
        mark_source_pages(document, source_bounds, replacements)
        mark_planned_breaks(document, planned_breaks)
        return self._save_document(document, settings)

    @staticmethod
    def _apply_typography(
        document: WordDocument,
        settings: ProfileSettings,
        *,
        pedagogical_styles: bool = False,
    ) -> None:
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
                styled = (
                    pedagogical_styles and paragraph.style.name in PEDAGOGICAL_STYLES
                )
                if element.xpath(".//w:drawing"):
                    paragraph.paragraph_format.line_spacing = 1
                elif not styled:
                    paragraph.paragraph_format.line_spacing = settings.line_spacing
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
                        if styled:
                            if settings.bold and run.bold is False:
                                run.bold = None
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
                            _set_letter_spacing(
                                run._element.get_or_add_rPr(), settings.letter_spacing
                            )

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
EXERCISE_STYLE = "Exercice"
STATEMENT_STYLE = "Énoncé"
QUESTION_STYLE = "Question"
ANSWER_STYLE = "Réponse"
PEDAGOGICAL_STYLES = {
    TITLE_STYLE: "Heading 1",
    SECTION_STYLE: "Heading 2",
    EXERCISE_STYLE: SECTION_STYLE,
    STATEMENT_STYLE: "Normal",
    QUESTION_STYLE: "Normal",
    ANSWER_STYLE: "Normal",
}


def _create_pedagogical_styles(document, settings):
    for name, base in PEDAGOGICAL_STYLES.items():
        style = document.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = document.styles[base]
        style.font.name = settings.font
        style.font.size = Pt(
            settings.heading_font_size or settings.font_size
            if name == TITLE_STYLE
            else settings.font_size
        )
        style.paragraph_format.line_spacing = settings.line_spacing
        if settings.bold and base == "Normal":
            style.font.bold = True
        if settings.uppercase and base != SECTION_STYLE:
            style.font.all_caps = True
        if settings.letter_spacing is not None:
            _set_letter_spacing(style.element.get_or_add_rPr(), settings.letter_spacing)
    title = document.styles[TITLE_STYLE]
    title.font.color.rgb = RGBColor.from_string("FFFFFF")
    title.paragraph_format.space_before = Pt(0)
    document.styles[SECTION_STYLE].font.color.rgb = RGBColor.from_string("0070C0")


def _row_scale(row, settings, section):
    labels = [
        " " + " ".join(w.text for w in block.words) + " "
        for block in row
        if isinstance(block, OcrParagraph)
    ]
    text = "".join(labels)
    font = measurement_font(settings.font, settings.font_size, settings.bold, False)
    width = font.getlength(text.upper() if settings.uppercase else text) / 4
    width += len(text) * (settings.letter_spacing or 0)
    available = content_width(section).pt - width - 2
    pictures = sum(b.width_points for b in row if isinstance(b, SourceFigure))
    return min(1, available / pictures) if pictures else 0


def _append_structured_page(
    document: WordDocument,
    page: OcrPage,
    settings: ProfileSettings,
    exercise_layouts: list[ExerciseLayout],
    planned_breaks: list[tuple[Paragraph, bool]],
) -> list[Table]:
    maximum = settings.max_exercises_per_page
    black_title_banner = settings.black_title_banner
    tables = []
    styles = {
        "title": TITLE_STYLE,
        "section": SECTION_STYLE,
        "instruction": STATEMENT_STYLE,
        "answer": ANSWER_STYLE,
    }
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
    preamble_end = groups[0].begin if groups else len(blocks)
    rows = {
        start: end
        for start, end in visual_rows(blocks)
        if end <= preamble_end
        or (
            all(
                isinstance(b, SourceFigure) or b.role == "caption"
                for b in blocks[start:end]
            )
            and any(group.start < start and end <= group.end for group in groups)
        )
    }
    scales = {
        start: _row_scale(blocks[start:end], settings, document.sections[-1])
        for start, end in rows.items()
    }
    row_end = 0
    for index, content in enumerate(blocks):
        if index < row_end:
            continue
        if index in rows and scales[index] > 0:
            row_end = rows[index]
            row = sorted(blocks[index:row_end], key=lambda block: _box(block).left)
            paragraph = document.add_paragraph()
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.keep_together = True
            paragraph.paragraph_format.keep_with_next = (
                row_end == preamble_end and bool(groups) or row_end - 1 in joined
            )
            for block in row:
                if isinstance(block, SourceFigure):
                    _append_picture(document, paragraph, block, scale=scales[index])
                elif isinstance(block, OcrParagraph):
                    paragraph.add_run(" ")
                    _append_words(paragraph, block.words, settings)
                    paragraph.add_run(" ")
            elements.extend([paragraph._p] * len(row))
            previous = paragraph
            continue
        force_break = index in breaks
        if isinstance(content, OcrTable):
            if force_break:
                spacer = document.add_paragraph()
                spacer.paragraph_format.page_break_before = True
                if maximum is not None:
                    planned_breaks.append((spacer, True))
            table = _append_table(document, content, settings)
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
                if maximum is not None:
                    planned_breaks.append((paragraph, False))
            _append_picture(document, paragraph, content)
            if (
                content.writing_grids
                and index
                and isinstance(blocks[index - 1], OcrTable)
            ):
                paragraph.paragraph_format.space_before = Pt(6)
            paragraph.paragraph_format.keep_with_next = index in joined or (
                index + 1 == preamble_end and bool(groups)
            )
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            elements.append(paragraph._p)
            previous = paragraph
            continue
        style = styles.get(content.role)
        text = " ".join(word.text for word in content.words)
        if content.role == "section" and PROBLEM.match(text):
            style = EXERCISE_STYLE
        elif content.role == "body" and text.endswith("?"):
            style = QUESTION_STYLE
        paragraph = document.add_paragraph(style=style)
        elements.append(paragraph._p)
        previous = paragraph
        if page.exercises:
            paragraph.paragraph_format.keep_together = True
            paragraph.paragraph_format.keep_with_next = index in joined
        if force_break:
            paragraph.paragraph_format.page_break_before = True
            if maximum is not None:
                planned_breaks.append((paragraph, False))
        if content.role == "title":
            shading = OxmlElement("w:shd")
            shading.set(qn("w:fill"), "000000" if black_title_banner else "0070C0")
            paragraph._element.get_or_add_pPr().append(shading)
            if page.printed_number is not None:
                paragraph.add_run(f"{page.printed_number}. ")
        _append_words(paragraph, content.words, settings)
        if black_title_banner and content.role == "title":
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for run in paragraph.runs:
                run.bold = True
                run.font.all_caps = True
    if groups:
        exercise_layouts.append(ExerciseLayout(page.number, blocks, elements, groups))
    return tables


def _append_table(
    document: WordDocument, source: OcrTable, settings: ProfileSettings | None
) -> Table:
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
                    _append_words(paragraph, tuple(line), settings)
                    paragraph.add_run().add_break()
                    line.clear()
                line.append(word)
            _append_words(paragraph, tuple(line), settings)
    for top, left, bottom, right in source.merges:
        table.cell(top, left).merge(table.cell(bottom, right))
    return table


def _append_words(
    paragraph: Paragraph, words: tuple[OcrWord, ...], settings: ProfileSettings | None
) -> None:
    keep_color = settings is None or bool(
        settings.reading_aids and settings.reading_aids.preserve_source
    )
    keep_script = settings is None or settings.preserve_script
    allow_color = paragraph.style.name != TITLE_STYLE
    for index, word in enumerate(words):
        if index:
            paragraph.add_run(" ")
        if word.writing_grid:
            _append_picture(paragraph.part.document, paragraph, word.writing_grid)
            continue
        spans = [
            s
            for s in word.source_spans
            if 0 <= s.start < s.end <= len(word.text)
            and (keep_color and allow_color and s.color or keep_script and s.family)
        ]
        bounds = sorted(
            {0, len(word.text), *(i for s in spans for i in (s.start, s.end))}
        )
        for start, end in zip(bounds, bounds[1:]):
            run = paragraph.add_run(word.text[start:end])
            run.bold = word.source_bold
            run.underline = word.source_underline
            span = next((s for s in spans if s.start <= start and end <= s.end), None)
            color = span.color if span and keep_color and span.color else word.color
            if color and allow_color:
                run.font.color.rgb = RGBColor.from_string(color)
            if span and span.family and keep_script:
                run.font.name = span.family
            if word.uncertain and settings is not None:
                run.font.highlight_color = WD_COLOR_INDEX.YELLOW


def _append_ocr_content(
    document: WordDocument,
    page: OcrPage,
    settings: ProfileSettings | None,
    *,
    maximum: int | None,
    planned_breaks: list[tuple[Paragraph, bool]],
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
            planned_breaks.append((paragraph, False))
        _append_words(paragraph, words, settings)
    while next_figure is not None:
        append_figure(next_figure, followed_by_text=False)
        next_figure = next(figures, None)
    if previous is None:
        add_paragraph()
    return paragraphs


def _append_picture(
    document: WordDocument,
    paragraph: Paragraph,
    figure: SourceFigure,
    *,
    scale: float = 1,
) -> None:
    section = document.sections[-1]
    picture_width = min(content_width(section), Pt(figure.width_points * scale))
    picture = paragraph.add_run().add_picture(BytesIO(figure.png), width=picture_width)
    if figure.writing_grids:
        picture._inline.docPr.set("descr", "Grille d’écriture")


def _uses_script(run: Run, paragraph: Paragraph) -> bool:
    font = _latin_font(run._element.rPr)
    if font is not None:
        return script_family(font) is not None
    styles = [paragraph.style]
    if run._element.style:
        styles.insert(0, run.style)
    for style in styles:
        visited = set()
        while style is not None and style.style_id not in visited:
            font = _latin_font(style.element.rPr)
            if font is not None:
                return script_family(font) is not None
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


def _set_letter_spacing(properties: CT_RPr, points: int) -> None:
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
