from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from src.adapters.word import DocumentTooLarge, InvalidDocument

MAX_PAGES = 30
MAX_PAGE_STREAM_BYTES = 2 * 1024 * 1024
MAX_TEXT_CHARS = 250_000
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


def extract_pdf_pages(source: bytes) -> list[tuple[str, ...]]:
    try:
        reader = PdfReader(BytesIO(source))
        if reader.is_encrypted:
            raise InvalidDocument("Le PDF est chiffré.")
        if len(reader.pages) > MAX_PAGES:
            raise DocumentTooLarge(f"Le PDF dépasse la limite de {MAX_PAGES} pages.")

        pages = []
        text_size = 0
        for number, page in enumerate(reader.pages, start=1):
            stream = page.get_contents()
            if stream is not None:
                if len(stream.get_data()) > MAX_PAGE_STREAM_BYTES:
                    raise DocumentTooLarge(
                        f"La page {number} du PDF est trop complexe."
                    )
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
            text_size += sum(map(len, lines))
            if text_size > MAX_TEXT_CHARS:
                raise DocumentTooLarge("Le texte extrait du PDF est trop volumineux.")
            if any(ord(char) < 32 and char != "\t" for line in lines for char in line):
                raise InvalidDocument(f"Le texte de la page {number} est illisible.")
            pages.append(lines)
        if not pages:
            raise InvalidDocument("Le PDF ne contient aucune page.")
        return pages
    except (InvalidDocument, DocumentTooLarge):
        raise
    except (PyPdfError, ValueError, RecursionError) as error:
        raise InvalidDocument("Le contenu n’est pas un PDF lisible.") from error
