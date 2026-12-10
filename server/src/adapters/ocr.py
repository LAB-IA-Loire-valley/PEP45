import csv
import os
import subprocess
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from io import BytesIO, StringIO
from itertools import groupby
from math import isfinite, sqrt
from pathlib import Path

from pypdfium2 import PdfDocument, PdfiumError

from src.adapters.pdf_figures import capture_source_visual, extract_isolated_figures
from src.domain.ocr import (
    OcrError,
    OcrPage,
    OcrWord,
    SourceBox,
    SourceFigure,
    SourceVisual,
)

MIN_CONFIDENCE = 75.0
MAX_RENDER_PIXELS = 14_000_000
TARGET_SCALE = 300 / 72


def parse_tesseract_tsv(tsv: str, *, page_number: int = 1) -> OcrPage:
    rows = csv.DictReader(StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    words = (
        row for row in rows if row.get("level") == "5" and row.get("text", "").strip()
    )
    lines = []
    for _, line in groupby(
        words, key=lambda row: (row["block_num"], row["par_num"], row["line_num"])
    ):
        line_words = []
        for row in line:
            confidence = float(row["conf"])
            left, top, width, height = (
                int(row[key]) for key in ("left", "top", "width", "height")
            )
            box = SourceBox(left, top, left + width, top + height)
            line_words.append(OcrWord(row["text"], confidence < MIN_CONFIDENCE, box))
        lines.append(tuple(line_words))
    return OcrPage(page_number, tuple(lines))


@contextmanager
def open_pdf_ocr(source: bytes | Path) -> Iterator[Callable[[int], OcrPage]]:
    pdf = None

    def recognize(page_number: int) -> OcrPage:
        nonlocal pdf
        if pdf is None:
            try:
                pdf = PdfDocument(source)
            except (PdfiumError, OSError) as error:
                raise OcrError("Le PDF ne peut pas être ouvert pour l’OCR.") from error
        return recognize_pdf_page(pdf, page_number)

    try:
        yield recognize
    finally:
        if pdf is not None:
            pdf.close()


def _render_pdf_page(
    pdf: PdfDocument, page_number: int
) -> tuple[bytes, tuple[SourceFigure, ...], SourceVisual | None]:
    try:
        with closing(pdf[page_number - 1]) as page:
            width, height = page.get_size()
            if not (isfinite(width * height) and width > 0 and height > 0):
                raise OcrError(
                    f"Les dimensions de la page {page_number} sont invalides."
                )
            scale = min(TARGET_SCALE, sqrt(MAX_RENDER_PIXELS / (width * height)))
            if max(width, height) * scale > 12_000:
                raise OcrError(
                    f"Les dimensions de la page {page_number} sont trop grandes."
                )
            output = BytesIO()
            with closing(page.render(scale=scale)) as bitmap, bitmap.to_pil() as image:
                image.save(output, format="PNG", dpi=(300, 300))
                figures = extract_isolated_figures(page, bitmap, image)
                source_visual = capture_source_visual(image) if not figures else None
            return output.getvalue(), figures, source_visual
    except (PdfiumError, IndexError, OSError) as error:
        raise OcrError(
            f"Impossible de rendre la page {page_number} pour l’OCR."
        ) from error


def recognize_pdf_page(pdf: PdfDocument, page_number: int) -> OcrPage:
    image, figures, source_visual = _render_pdf_page(pdf, page_number)
    command = os.getenv("PEP45_TESSERACT_BIN", "tesseract")
    try:
        result = subprocess.run(
            [command, "stdin", "stdout", "-l", "fra", "--psm", "3", "tsv"],
            input=image,
            capture_output=True,
            check=True,
            timeout=25,
        )
    except (FileNotFoundError, PermissionError, subprocess.CalledProcessError) as error:
        raise OcrError(
            "L’OCR local est indisponible. Vérifie Tesseract et la langue fra."
        ) from error
    except subprocess.TimeoutExpired as error:
        raise OcrError(
            f"L’OCR de la page {page_number} a dépassé le délai maximal."
        ) from error
    page = parse_tesseract_tsv(result.stdout.decode("utf-8"), page_number=page_number)
    if not figures:
        return OcrPage(page.number, page.lines, source_visual=source_visual)
    # Keep labels already visible in a recovered image from appearing twice.
    lines = (
        tuple(
            word
            for word in line
            if word.box is None
            or all(not figure.box.contains(word.box) for figure in figures)
        )
        for line in page.lines
    )
    return OcrPage(page.number, tuple(line for line in lines if line), figures)
