from collections.abc import Iterable
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.document import Document as WordDocument
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.oxml.text.font import CT_RPr
from docx.parts.hdrftr import FooterPart, HeaderPart
from docx.shared import Emu, Mm, Pt, RGBColor
from docx.text.hyperlink import Hyperlink
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from lxml.etree import XMLSyntaxError

from src.adapters.word_colors import apply_grayscale_text
from src.adapters.word_emphasis import frame_source_bold
from src.domain.ocr import OcrPage, OcrTable, OcrWord, SourceFigure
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

        if settings.box_source_bold:
            frame_source_bold(document, has_source_styles=True)
        return self._apply_styles(document, settings)

    def format_text_pages(
        self, pages: Iterable[tuple[str, ...] | OcrPage], settings: ProfileSettings
    ) -> bytes:
        document = Document()
        section = document.sections[0]
        section.page_width = Mm(210)
        section.page_height = Mm(297)
        section.left_margin = Pt(36)
        section.right_margin = Pt(36)
        section.top_margin = Pt(36)
        section.bottom_margin = Pt(36)
        for page_index, lines in enumerate(pages):
            if isinstance(lines, OcrPage):
                if lines.paragraphs is not None:
                    _append_structured_page(document, lines, new_page=page_index > 0)
                else:
                    _append_ocr_content(document, lines, new_page=page_index > 0)
                continue
            for line_index, line in enumerate(lines):
                paragraph = document.add_paragraph(line)
                if page_index > 0 and line_index == 0:
                    paragraph.paragraph_format.page_break_before = True
        if settings.box_source_bold:
            frame_source_bold(document, has_source_styles=False)
        return self._apply_styles(document, settings)

    @staticmethod
    def _apply_styles(document: WordDocument, settings: ProfileSettings) -> bytes:
        parts = [document.part]
        parts.extend(
            part
            for part in document.part.package.parts
            if isinstance(part, (HeaderPart, FooterPart))
        )
        for part in parts:
            for element in part.element.iter(qn("w:p")):
                paragraph = Paragraph(element, document)
                paragraph.paragraph_format.line_spacing = settings.line_spacing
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
        output = BytesIO()
        document.save(output)
        return output.getvalue()


TITLE_STYLE = "Titre de leçon"
SECTION_STYLE = "Rubrique d’adaptation"


def _append_structured_page(
    document: WordDocument, page: OcrPage, *, new_page: bool
) -> None:
    if TITLE_STYLE not in document.styles:
        title = document.styles.add_style(TITLE_STYLE, WD_STYLE_TYPE.PARAGRAPH)
        title.base_style = document.styles["Heading 1"]
        title.font.color.rgb = RGBColor.from_string("FFFFFF")
        title.paragraph_format.space_before = Pt(0)
        section = document.styles.add_style(SECTION_STYLE, WD_STYLE_TYPE.PARAGRAPH)
        section.base_style = document.styles["Heading 2"]
        section.font.color.rgb = RGBColor.from_string("0070C0")
    styles = {"title": TITLE_STYLE, "section": SECTION_STYLE}
    for index, content in enumerate(page.paragraphs or ()):
        if isinstance(content, OcrTable):
            if index == 0 and new_page:
                document.add_paragraph().paragraph_format.page_break_before = True
            _append_table(document, content)
            continue
        paragraph = document.add_paragraph(style=styles.get(content.role))
        if index == 0:
            paragraph.paragraph_format.page_break_before = new_page
        if content.role == "title":
            shading = OxmlElement("w:shd")
            shading.set(qn("w:fill"), "0070C0")
            paragraph._element.get_or_add_pPr().append(shading)
            if page.printed_number is not None:
                paragraph.add_run(f"{page.printed_number}. ")
        _append_words(paragraph, content.words)


def _append_table(document: WordDocument, source: OcrTable) -> None:
    table = document.add_table(rows=len(source.cells), cols=len(source.column_widths))
    table.style = "Table Grid"
    table.autofit = False
    section = document.sections[-1]
    width = section.page_width - section.left_margin - section.right_margin
    total = sum(source.column_widths)
    for column, source_width in zip(table.columns, source.column_widths, strict=True):
        column.width = Emu(round(width * source_width / total))
        for cell in column.cells:
            cell.width = column.width
    for row, original in zip(table.rows, source.cells, strict=True):
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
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


def _append_words(paragraph: Paragraph, words: tuple[OcrWord, ...]) -> None:
    for index, word in enumerate(words):
        if index:
            paragraph.add_run(" ")
        run = paragraph.add_run(word.text)
        if word.color is not None and paragraph.style.name != TITLE_STYLE:
            run.font.color.rgb = RGBColor.from_string(word.color)
        if word.uncertain:
            run.font.highlight_color = WD_COLOR_INDEX.YELLOW


def _append_ocr_content(
    document: WordDocument, page: OcrPage, *, new_page: bool
) -> None:
    figures = iter(
        sorted(page.figures, key=lambda figure: (figure.box.top, figure.box.left))
    )
    next_figure = next(figures, None)
    section = document.sections[-1]
    content_width = section.page_width - section.left_margin - section.right_margin
    previous: Paragraph | None = None

    def add_paragraph() -> Paragraph:
        nonlocal previous
        paragraph = document.add_paragraph()
        if previous is None and new_page:
            paragraph.paragraph_format.page_break_before = True
        previous = paragraph
        return paragraph

    def append_figure(figure: SourceFigure, *, followed_by_text: bool) -> None:
        if previous is not None:
            previous.paragraph_format.keep_with_next = True
        paragraph = add_paragraph()
        picture_width = min(content_width, Pt(figure.width_points))
        paragraph.add_run().add_picture(BytesIO(figure.png), width=picture_width)
        paragraph.paragraph_format.keep_with_next = followed_by_text

    for words in page.lines:
        line_top = min(
            (word.box.top for word in words if word.box is not None), default=-1
        )
        while next_figure is not None and next_figure.box.top < line_top:
            append_figure(next_figure, followed_by_text=True)
            next_figure = next(figures, None)
        _append_words(add_paragraph(), words)
    while next_figure is not None:
        append_figure(next_figure, followed_by_text=False)
        next_figure = next(figures, None)
    if previous is None:
        add_paragraph()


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
