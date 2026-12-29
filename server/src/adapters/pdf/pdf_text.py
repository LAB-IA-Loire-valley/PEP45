from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO
from typing import BinaryIO

from pypdf import PageObject, PdfReader
from pypdf.errors import PyPdfError

from src.adapters.pdf.pdf_heading import printed_footer_label
from src.adapters.word.formatter import DocumentTooLarge, InvalidDocument
from src.domain.emphasis import has_source_reference
from src.domain.ocr import OcrError, OcrPage, OcrWord

MAX_PAGE_STREAM_BYTES = 2 * 1024 * 1024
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


class OcrRequired(InvalidDocument):
    """The selected page includes rendered text the native parser cannot read."""


@contextmanager
def _read_pdf(source: bytes | BinaryIO) -> Iterator[PdfReader]:
    try:
        with PdfReader(
            BytesIO(source) if isinstance(source, bytes) else source
        ) as reader:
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


def _read_lines(
    page: PageObject,
    number: int,
    *,
    detect_columns: bool = False,
    footers: set[str] | None = None,
) -> tuple[str, ...]:
    stream = page.get_contents()
    if stream is not None:
        if len(stream.get_data()) > MAX_PAGE_STREAM_BYTES:
            raise OcrRequired(f"La page {number} nécessite un OCR local.")
        if any(
            _draws_image(page, operands, operator)
            or (operator == b"Tr" and operands and operands[0] in (3, 7))
            for operands, operator in stream.operations
        ):
            raise OcrRequired(f"La page {number} nécessite un OCR local.")
        if any(operator in VISUAL_OPERATORS for _, operator in stream.operations):
            raise OcrRequired(
                f"La page {number} contient des éléments visuels qui nécessitent un OCR local."
            )
    # Even a PDF with no drawing operators can have independent text columns.
    # Look for repeated baselines with widely separated text origins.
    spans: dict[int, tuple[float, float]] = {}

    def record(text, cm, tm, _font, _size):
        if not text.strip():
            return
        x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
        y = round(tm[4] * cm[1] + tm[5] * cm[3] + cm[5])
        if detect_columns:
            left, right = spans.get(y, (x, x))
            spans[y] = min(left, x), max(right, x)
        if (
            footers is not None
            and not page.rotation
            and float(page.cropbox.bottom)
            <= y
            <= float(page.cropbox.bottom) + float(page.cropbox.height) * 0.10
            and (label := printed_footer_label(text))
        ):
            footers.add(label)

    text = page.extract_text(
        visitor_text=record if detect_columns or footers is not None else None
    )
    if detect_columns:
        gap = float(page.cropbox.width) * 0.30
        if sum(right - left >= gap for left, right in spans.values()) >= 2:
            raise OcrRequired(f"La page {number} nécessite une analyse des colonnes.")
    lines = tuple(line.strip() for line in text.splitlines() if line.strip())
    if not lines:
        raise OcrRequired(f"Aucun texte extractible sur la page {number}.")
    if any(ord(char) < 32 and char != "\t" for line in lines for char in line):
        raise InvalidDocument(f"Le texte de la page {number} est illisible.")
    return lines


def _page_at(reader: PdfReader, number: int) -> PageObject:
    if not 1 <= number <= len(reader.pages):
        raise InvalidDocument(f"La page {number} n’existe pas dans ce PDF.")
    return reader.pages[number - 1]


def preview_pdf_page(
    source: bytes | BinaryIO, number: int
) -> tuple[int, str | None, str | None]:
    with _read_pdf(source) as reader:
        page = _page_at(reader, number)
        try:
            text = "\n".join(_read_lines(page, number))[:PREVIEW_CHARS]
        except (InvalidDocument, DocumentTooLarge) as error:
            return len(reader.pages), None, str(error)
        return len(reader.pages), text, None


def iter_pdf_pages(
    source: bytes | BinaryIO,
    *,
    selected_pages: tuple[int, ...] | None = None,
    recognize: Callable[[int], OcrPage] | None = None,
    recognize_emphasis: Callable[[int], OcrPage] | None = None,
    positioned: bool = False,
    detect_columns: bool = False,
    include_source_labels: bool = False,
    on_page_size: Callable[[float, float], None] | None = None,
    on_page_start: Callable[[int, int, int], None] | None = None,
) -> Iterator[tuple[str, ...] | OcrPage]:
    with _read_pdf(source) as reader:
        numbers = (
            range(1, len(reader.pages) + 1)
            if selected_pages is None
            else selected_pages
        )
        if selected_pages:
            _page_at(reader, selected_pages[-1])
        labels = (
            reader.page_labels
            if include_source_labels and "/PageLabels" in reader.root_object
            else ()
        )
        for completed, number in enumerate(numbers):
            if on_page_start is not None:
                on_page_start(number, completed, len(numbers))
            source_page = _page_at(reader, number)
            if on_page_size is not None:
                box = source_page.cropbox
                width, height = float(box.width), float(box.height)
                if source_page.rotation % 180:
                    width, height = height, width
                on_page_size(width, height)
            metadata = labels[number - 1].strip() if labels else None
            if metadata and (len(metadata) > 24 or not metadata.isprintable()):
                metadata = None
            if positioned and recognize is not None:
                page = recognize(number)
            else:
                footers = set() if include_source_labels else None
                try:
                    lines = _read_lines(
                        source_page,
                        number,
                        detect_columns=detect_columns,
                        footers=footers,
                    )
                except OcrRequired:
                    if recognize is None:
                        raise
                    page = recognize(number)
                else:
                    if recognize_emphasis and any(
                        has_source_reference(line) for line in lines
                    ):
                        page = recognize_emphasis(number)
                    elif include_source_labels:
                        label = next(iter(footers)) if len(footers) == 1 else None
                        if label and lines[-1] == label:
                            lines = lines[:-1]
                        page = OcrPage(
                            number,
                            tuple((OcrWord(line, False),) for line in lines),
                            source_label=label,
                        )
                    else:
                        yield lines
                        continue
            yield (
                replace(page, source_label=metadata)
                if metadata and not page.source_label
                else page
            )
