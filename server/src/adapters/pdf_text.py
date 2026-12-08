from contextlib import contextmanager
from io import BytesIO

from pypdf import PageObject, PdfReader
from pypdf.errors import PyPdfError

from src.adapters.word import DocumentTooLarge, InvalidDocument
from src.domain.pdf_pages import MAX_SELECTED_PAGES

MAX_PAGE_STREAM_BYTES = 2 * 1024 * 1024
MAX_TEXT_CHARS = 250_000
PREVIEW_CHARS = 600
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


@contextmanager
def _read_pdf(source: bytes):
    try:
        with PdfReader(BytesIO(source)) as reader:
            if reader.is_encrypted:
                raise InvalidDocument("Le PDF est chiffré.")
            if len(reader.pages) == 0:
                raise InvalidDocument("Le PDF ne contient aucune page.")
            yield reader
    except (InvalidDocument, DocumentTooLarge):
        raise
    except (PyPdfError, ValueError, RecursionError) as error:
        raise InvalidDocument("Le contenu n’est pas un PDF lisible.") from error


def _read_lines(page: PageObject, number: int) -> tuple[str, ...]:
    stream = page.get_contents()
    if stream is not None:
        if len(stream.get_data()) > MAX_PAGE_STREAM_BYTES:
            raise DocumentTooLarge(f"La page {number} du PDF est trop complexe.")
        if any(
            operator in VISUAL_OPERATORS
            or (operator == b"Tr" and operands and operands[0] in (3, 7))
            for operands, operator in stream.operations
        ):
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
    source: bytes, *, selected_pages: tuple[int, ...] | None = None
) -> list[tuple[str, ...]]:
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
        pages = []
        text_size = 0
        for number in numbers:
            lines = _read_lines(_page_at(reader, number), number)
            text_size += sum(map(len, lines))
            if text_size > MAX_TEXT_CHARS:
                raise DocumentTooLarge("Le texte extrait du PDF est trop volumineux.")
            pages.append(lines)
        return pages
