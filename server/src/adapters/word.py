from collections.abc import Iterable
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.document import Document as WordDocument
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml.ns import qn
from docx.parts.hdrftr import FooterPart, HeaderPart
from docx.shared import Pt
from docx.text.hyperlink import Hyperlink
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError

from src.domain.ocr import OcrPage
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

        return self._apply_styles(document, settings)

    def format_text_pages(
        self, pages: Iterable[tuple[str, ...] | OcrPage], settings: ProfileSettings
    ) -> bytes:
        document = Document()
        for page_index, lines in enumerate(pages):
            if isinstance(lines, OcrPage):
                message = (
                    "Relire le texte et vérifier les visuels."
                    if lines.lines
                    else "Aucun texte détecté. Vérifier la page et ses visuels."
                )
                notice = document.add_paragraph(
                    f"OCR — page source {lines.number}. {message}"
                )
                notice.paragraph_format.page_break_before = page_index > 0
                notice.paragraph_format.keep_with_next = True
                for words in lines.lines:
                    paragraph = document.add_paragraph()
                    for index, word in enumerate(words):
                        if index:
                            paragraph.add_run(" ")
                        run = paragraph.add_run(word.text)
                        if word.uncertain:
                            run.font.highlight_color = WD_COLOR_INDEX.YELLOW
                continue
            for line_index, line in enumerate(lines):
                paragraph = document.add_paragraph(line)
                if page_index > 0 and line_index == 0:
                    paragraph.paragraph_format.page_break_before = True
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
                for item in paragraph.iter_inner_content():
                    runs = item.runs if isinstance(item, Hyperlink) else (item,)
                    for run in runs:
                        if not run.text:
                            continue
                        run.font.name = settings.font
                        fonts = run._element.get_or_add_rPr().get_or_add_rFonts()
                        for attribute in ("asciiTheme", "hAnsiTheme"):
                            fonts.attrib.pop(qn(f"w:{attribute}"), None)
                        run.font.size = Pt(settings.font_size)
                        if settings.bold:
                            run.bold = True

        output = BytesIO()
        document.save(output)
        return output.getvalue()
