import csv
import os
import subprocess
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import replace
from io import BytesIO, StringIO
from itertools import groupby
from math import isfinite, sqrt
from pathlib import Path

from PIL import Image, ImageOps
from pypdfium2 import PdfDocument, PdfiumError

from src.adapters.column_layout import reconstruct_columns, reconstruct_numbered_heading
from src.adapters.ocr_detail import color_ocr_words, enrich_ocr_paragraph
from src.adapters.pdf_figures import extract_isolated_figures
from src.adapters.table_layout import TableGrid, detect_pdf_grids, reconstruct_tables
from src.domain.ocr import (
    OcrError,
    OcrPage,
    OcrParagraph,
    OcrWord,
    PageReview,
    SourceBox,
    SourceFigure,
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
def open_pdf_ocr(
    source: bytes | Path, *, review_page: PageReview | None = None
) -> Iterator[Callable[[int], OcrPage]]:
    pdf = None

    def recognize(page_number: int) -> OcrPage:
        nonlocal pdf
        if pdf is None:
            try:
                pdf = PdfDocument(source)
            except (PdfiumError, OSError) as error:
                raise OcrError("Le PDF ne peut pas être ouvert pour l’OCR.") from error
        if review_page is None:
            return recognize_pdf_page(pdf, page_number)
        return recognize_pdf_page(pdf, page_number, review_page=review_page)

    try:
        yield recognize
    finally:
        if pdf is not None:
            pdf.close()


def _render_pdf_page(
    pdf: PdfDocument, page_number: int
) -> tuple[bytes, tuple[SourceFigure, ...], tuple[TableGrid, ...]]:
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
                try:
                    grids = detect_pdf_grids(page, bitmap) if not figures else ()
                except PdfiumError:
                    grids = ()
            return output.getvalue(), figures, grids
    except (PdfiumError, IndexError, OSError) as error:
        raise OcrError(
            f"Impossible de rendre la page {page_number} pour l’OCR."
        ) from error


def _recognize_raster(
    image: bytes, page_number: int, *, mode: int = 3, digits_only: bool = False
) -> OcrPage:
    command = os.getenv("PEP45_TESSERACT_BIN", "tesseract")
    arguments = [command, "stdin", "stdout", "-l", "fra", "--psm", str(mode)]
    if digits_only:
        arguments.extend(("-c", "tessedit_char_whitelist=0123456789"))
    try:
        result = subprocess.run(
            [*arguments, "tsv"],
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
    return parse_tesseract_tsv(result.stdout.decode("utf-8"), page_number=page_number)


def _printed_number(raster: Image.Image, page_number: int) -> str | None:
    # A light number in a small dark badge above a centered textbook heading.
    width, height = raster.size
    box = (
        round(width * 0.464),
        round(height * 0.027),
        round(width * 0.536),
        round(height * 0.053),
    )
    with raster.crop(box) as crop:
        light_ink = crop.convert("L").point(lambda value: 0 if value > 220 else 255)
        ratio = light_ink.histogram()[0] / (light_ink.width * light_ink.height)
        if not 0.06 <= ratio <= 0.60:
            return None
        prepared = BytesIO()
        ImageOps.expand(light_ink, border=14, fill=255).save(
            prepared, format="PNG", dpi=(300, 300)
        )
    try:
        page = _recognize_raster(
            prepared.getvalue(), page_number, mode=7, digits_only=True
        )
    except OcrError:
        return None
    words = [word for line in page.lines for word in line]
    if (
        len(words) == 1
        and not words[0].uncertain
        and words[0].text.isascii()
        and words[0].text.isdigit()
        and len(words[0].text) <= 4
    ):
        return words[0].text
    return None


def _read_region(
    raster: Image.Image,
    box: SourceBox,
    page_number: int,
    *,
    is_heading: bool,
    mode: int = 7,
) -> tuple[OcrWord, ...]:
    with raster.crop((box.left, box.top, box.right, box.bottom)) as region:
        prepared = BytesIO()
        grayscale = region.convert("L")
        if is_heading:
            ImageOps.autocontrast(grayscale).save(
                prepared, format="PNG", dpi=(300, 300)
            )
        else:
            grayscale.point(lambda value: 0 if value < 155 else 255).save(
                prepared, format="PNG", dpi=(300, 300)
            )
    try:
        heading = _recognize_raster(prepared.getvalue(), page_number, mode=mode)
    except OcrError:
        return ()
    words = tuple(
        word
        for line in heading.lines
        for word in line
        if not is_heading or any(char.isalpha() for char in word.text)
    )
    if not words or (is_heading and len(words) > 5):
        return ()
    return tuple(
        replace(
            word,
            box=SourceBox(
                word.box.left + box.left,
                word.box.top + box.top,
                word.box.right + box.left,
                word.box.bottom + box.top,
            ),
        )
        for word in words
        if word.box is not None
    )


def recognize_pdf_page(
    pdf: PdfDocument, page_number: int, *, review_page: PageReview | None = None
) -> OcrPage:
    image, figures, grids = _render_pdf_page(pdf, page_number)
    page = _recognize_raster(image, page_number)
    if review_page is not None and page.lines:
        page = review_page(image, page)
    if not figures:
        printed = None
        with Image.open(BytesIO(image)) as source, source.convert("RGB") as raster:
            paragraphs = reconstruct_columns(
                page.lines,
                raster.width,
                raster.height,
                lambda box: _read_region(raster, box, page_number, is_heading=True),
            )
            if paragraphs is not None:
                paragraphs = tuple(
                    enrich_ocr_paragraph(
                        paragraph,
                        raster,
                        lambda box: _read_region(
                            raster, box, page_number, is_heading=False
                        ),
                    )
                    for paragraph in paragraphs
                )
            elif grids:
                paragraphs = reconstruct_tables(
                    page.lines,
                    grids,
                    raster.width,
                    lambda box: color_ocr_words(
                        _read_region(
                            raster, box, page_number, is_heading=False, mode=6
                        ),
                        raster,
                    ),
                )
            if (
                paragraphs is None
                or isinstance(paragraphs[0], OcrParagraph)
                and paragraphs[0].role == "title"
            ):
                printed = _printed_number(raster, page_number)
            if paragraphs is None and printed is not None:
                paragraphs = reconstruct_numbered_heading(
                    page.lines, raster.width, raster.height
                )
        return replace(
            page,
            paragraphs=paragraphs,
            printed_number=printed,
        )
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
