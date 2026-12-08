from collections.abc import Callable
from contextlib import contextmanager
from io import BytesIO

from pypdf import PageObject, PdfReader
from pypdf.errors import PyPdfError

from src.adapters.word import DocumentTooLarge, InvalidDocument
from src.domain.ocr import OcrError, OcrPage
from src.domain.pdf_pages import MAX_SELECTED_PAGES

MAX_PAGE_STREAM_BYTES = 2 * 1024 * 1024
MAX_TEXT_CHARS = 250_000
PREVIEW_CHARS = 600
MAX_OCR_PAGES = 8
VISUAL_OPERATORS = {
    b"Do",
    b"INLINE IMAGE",
    b"S",
    b"s",
    b"f",
    b"F",
    b"f*",
    b"B",
    b"B*",
    b"b",
    b"b*",
    b"sh",
}


class OcrRequired(InvalidDocument):
    """The selected page includes rendered text the native parser cannot read."""


@contextmanager
def _read_pdf(source: bytes):
    try:
        with PdfReader(BytesIO(source)) as reader:
            if reader.is_encrypted:
                raise InvalidDocument("Le PDF est chiffré.")
            if len(reader.pages) == 0:
                raise InvalidDocument("Le PDF ne contient aucune page.")
            yield reader
    except (InvalidDocument, DocumentTooLarge, OcrError):
        raise
    except (PyPdfError, ValueError, RecursionError) as error:
        raise InvalidDocument("Le contenu n’est pas un PDF lisible.") from error


def _draws_image(page: PageObject, operands, operator: bytes) -> bool:
    if operator == b"INLINE IMAGE":
        return True
    if operator != b"Do" or not operands:
        return False
    resources = page.get("/Resources")
    if resources is None:
        return False
    xobjects = resources.get_object().get("/XObject")
    if xobjects is None:
        return False
    drawn = xobjects.get_object().get(operands[0])
    return drawn is not None and drawn.get_object().get("/Subtype") == "/Image"


def _read_lines(page: PageObject, number: int) -> tuple[str, ...]:
    stream = page.get_contents()
    if stream is not None:
        if len(stream.get_data()) > MAX_PAGE_STREAM_BYTES:
            raise DocumentTooLarge(f"La page {number} du PDF est trop complexe.")
        if any(
            _draws_image(page, operands, operator)
            or (operator == b"Tr" and operands and operands[0] in (3, 7))
            for operands, operator in stream.operations
        ):
            raise OcrRequired(f"La page {number} nécessite un OCR local.")
        if any(operator in VISUAL_OPERATORS for _, operator in stream.operations):
            raise InvalidDocument(
                f"La page {number} contient des éléments visuels non pris en charge."
            )
    text = page.extract_text()
    lines = tuple(line.strip() for line in text.splitlines() if line.strip())
    if not lines:
        raise InvalidDocument(f"Aucun texte extractible sur la page {number}.")
    if any(ord(char) < 32 and char != "\t" for line in lines for char in line):
        raise InvalidDocument(f"Le texte de la page {number} est illisible.")
    return lines


def _page_at(reader: PdfReader, number: int) -> PageObject:
    if not 1 <= number <= len(reader.pages):
        raise InvalidDocument(f"La page {number} n’existe pas dans ce PDF.")
    return reader.pages[number - 1]


def preview_pdf_page(source: bytes, number: int) -> tuple[int, str | None, str | None]:
    with _read_pdf(source) as reader:
        page = _page_at(reader, number)
        try:
            text = "\n".join(_read_lines(page, number))[:PREVIEW_CHARS]
        except (InvalidDocument, DocumentTooLarge) as error:
            return len(reader.pages), None, str(error)
        return len(reader.pages), text, None


def extract_pdf_pages(
    source: bytes,
    *,
    selected_pages: tuple[int, ...] | None = None,
    recognize: Callable[[bytes, int], OcrPage] | None = None,
) -> list[tuple[str, ...] | OcrPage]:
    with _read_pdf(source) as reader:
        numbers = (
            range(1, len(reader.pages) + 1)
            if selected_pages is None
            else selected_pages
        )
        if len(numbers) > MAX_SELECTED_PAGES:
            raise DocumentTooLarge(
                f"Le traitement est limité à {MAX_SELECTED_PAGES} pages."
            )
        pages: list[tuple[str, ...] | OcrPage] = []
        text_size = 0
        ocr_count = 0
        for number in numbers:
            page_text: tuple[str, ...] | OcrPage
            try:
                page_text = _read_lines(_page_at(reader, number), number)
                text_size += sum(map(len, page_text))
            except OcrRequired:
                if recognize is None:
                    raise
                ocr_count += 1
                if ocr_count > MAX_OCR_PAGES:
                    raise DocumentTooLarge(
                        f"Le traitement OCR est limité à {MAX_OCR_PAGES} pages par demande."
                    ) from None
                page_text = recognize(source, number)
                text_size += sum(
                    len(word.text) for line in page_text.lines for word in line
                )
            if text_size > MAX_TEXT_CHARS:
                raise DocumentTooLarge("Le texte extrait du PDF est trop volumineux.")
            pages.append(page_text)
        return pages
