import csv
import logging
import os
import subprocess
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from io import BytesIO, StringIO
from itertools import groupby
from math import isfinite, sqrt
from pathlib import Path

from PIL import Image, ImageOps
from pypdfium2 import PdfDocument, PdfiumError

from src.adapters.exercises.structure import fuse_native, group_exercises
from src.adapters.exercises.writing_spaces import preserve_writing_grids
from src.adapters.pdf.column_layout import (
    reconstruct_columns,
    reconstruct_numbered_heading,
)
from src.adapters.pdf.ocr_detail import color_ocr_words, enrich_ocr_paragraph
from src.adapters.pdf.pdf_figures import extract_isolated_figures
from src.adapters.pdf.pdf_heading import native_numbered_heading
from src.adapters.pdf.pdf_native import (
    NativeLayer,
    merge_raster_regions,
    read_native_layer,
)
from src.adapters.pdf.pdf_raster_emphasis import add_raster_emphasis
from src.adapters.reading.source_reading import read_raster_styles
from src.adapters.word.table_layout import (
    TableGrid,
    detect_pdf_grids,
    reconstruct_tables,
)
from src.domain.emphasis import has_source_reference
from src.domain.ocr import (
    OcrError,
    OcrPage,
    OcrParagraph,
    OcrTable,
    OcrWord,
    PageReview,
    RasterReader,
    SourceBox,
    SourceFigure,
)

MIN_CONFIDENCE = 75.0
MAX_RENDER_PIXELS = 14_000_000
TARGET_SCALE = 300 / 72
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RenderedPage:
    image: bytes
    figures: tuple[SourceFigure, ...]
    grids: tuple[TableGrid, ...]
    heading: tuple[OcrWord, OcrWord] | None
    width_points: float
    native: NativeLayer | None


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
    source: bytes | Path,
    *,
    review_page: PageReview | None = None,
    review_layout: PageReview | None = None,
    read_surya: RasterReader | None = None,
    positioned: bool = False,
    detect_emphasis: bool = False,
    report_stage: Callable[[str, int], None] | None = None,
    allow_fallback: bool = True,
) -> Iterator[Callable[..., OcrPage]]:
    pdf = None

    def recognize(page_number: int, *, force_positioned: bool = False) -> OcrPage:
        nonlocal pdf
        if pdf is None:
            try:
                pdf = PdfDocument(source)
            except (PdfiumError, OSError) as error:
                raise OcrError("Le PDF ne peut pas être ouvert pour l’OCR.") from error
        if (
            review_page is None
            and review_layout is None
            and read_surya is None
            and not (positioned or force_positioned)
            and not detect_emphasis
            and report_stage is None
        ):
            return recognize_pdf_page(pdf, page_number)
        return recognize_pdf_page(
            pdf,
            page_number,
            review_page=review_page,
            review_layout=review_layout,
            read_surya=read_surya,
            positioned=positioned or force_positioned,
            detect_emphasis=detect_emphasis,
            report_stage=report_stage,
            allow_fallback=allow_fallback,
        )

    try:
        yield recognize
    finally:
        if pdf is not None:
            pdf.close()


def _render_pdf_page(
    pdf: PdfDocument,
    page_number: int,
    *,
    positioned: bool,
    detect_emphasis: bool = False,
) -> RenderedPage:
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
                    grids = detect_pdf_grids(page, bitmap)
                except PdfiumError:
                    grids = ()
                try:
                    heading = native_numbered_heading(page, bitmap)
                except PdfiumError:
                    heading = None
                if detect_emphasis and not positioned:
                    with closing(page.get_textpage()) as text:
                        positioned = has_source_reference(text.get_text_bounded())
                native = (
                    read_native_layer(
                        page, bitmap, figures, detect_emphasis=detect_emphasis
                    )
                    if positioned
                    else None
                )
            return RenderedPage(
                output.getvalue(), figures, grids, heading, width, native
            )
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
    pdf: PdfDocument,
    page_number: int,
    *,
    review_page: PageReview | None = None,
    review_layout: PageReview | None = None,
    read_surya: RasterReader | None = None,
    positioned: bool = False,
    detect_emphasis: bool = False,
    report_stage: Callable[[str, int], None] | None = None,
    allow_fallback: bool = True,
) -> OcrPage:
    rendered = _render_pdf_page(
        pdf,
        page_number,
        positioned=positioned or read_surya is not None,
        detect_emphasis=detect_emphasis,
    )

    def tesseract(image: bytes, number: int) -> OcrPage:
        if not allow_fallback:
            raise OcrError(f"Surya n’a pas pu lire la page {number}.")
        if report_stage is not None:
            report_stage("ocr", number)
        page = _recognize_raster(image, number)
        return (
            review_page(image, page) if review_page is not None and page.lines else page
        )

    if rendered.native is not None and (
        read_surya is not None or rendered.native.lines
    ):
        page = _read_positioned_page(
            rendered, rendered.native, page_number, read_surya, tesseract
        )
    else:
        page = _reconstruct_page(
            tesseract(rendered.image, page_number),
            rendered.image,
            rendered.figures,
            rendered.grids,
            rendered.heading,
        )
    if review_layout is not None:
        page = review_layout(
            rendered.image, replace(page, width_points=rendered.width_points)
        )
    if detect_emphasis:
        lines = (
            (
                block.words
                for block in page.paragraphs
                if isinstance(block, OcrParagraph)
            )
            if page.paragraphs is not None
            else page.lines
        )
        if any(has_source_reference(" ".join(w.text for w in line)) for line in lines):
            page = add_raster_emphasis(page, rendered.image)
    return page


def _recover_grids(page, rendered, native):
    blocks = list(page.paragraphs or (OcrParagraph(row) for row in page.lines))
    if page.paragraphs is None:
        blocks.extend(page.figures)
    alerts = list(page.alerts)
    with Image.open(BytesIO(rendered.image)) as raster:
        if not preserve_writing_grids(
            blocks, raster, native, rendered.width_points, alerts
        ):
            return page
    return replace(
        page,
        paragraphs=tuple(blocks),
        figures=tuple(b for b in blocks if isinstance(b, SourceFigure)),
        lines=tuple(b.words for b in blocks if isinstance(b, OcrParagraph)),
        alerts=tuple(dict.fromkeys(alerts)),
        needs_layout_review=page.needs_layout_review or bool(alerts),
    )


def _read_positioned_page(
    rendered: RenderedPage,
    native: NativeLayer,
    page_number: int,
    read_surya: RasterReader | None,
    tesseract: Callable[[bytes, int], OcrPage],
) -> OcrPage:
    if not native.lines and read_surya is not None:
        try:
            page = read_surya(rendered.image, page_number, rendered.width_points)
            logger.info("Page %s : Surya en page entière.", page_number)
            styled = read_raster_styles(page, rendered.image)
            return group_exercises(_recover_grids(styled, rendered, native))
        except OcrError:
            logger.warning(
                "Page %s : Surya indisponible, reprise par Tesseract.", page_number
            )
            fallback = _reconstruct_page(
                tesseract(rendered.image, page_number),
                rendered.image,
                rendered.figures,
                rendered.grids,
                rendered.heading,
            )
            return replace(fallback, needs_layout_review=True)

    figures = tuple(
        figure
        for figure in rendered.figures
        if not any(area.contains(figure.box) for area in native.raster_regions)
    )
    base = _assemble_positioned_page(
        OcrPage(page_number, native.lines),
        rendered.image,
        figures,
        rendered.grids,
        rendered.heading,
    )
    with Image.open(BytesIO(rendered.image)) as raster:
        mixed = any(
            (r.right - r.left) * (r.bottom - r.top)
            > raster.width * raster.height * 0.16
            for r in native.raster_regions
        )
    complex_layout = len(native.lines) >= 4 or len(native.paths) >= 8
    structured_native = len(native.lines) >= 4 and len(native.paths) >= 8
    if read_surya is not None and complex_layout and (not mixed or structured_native):
        try:
            layout = read_surya(rendered.image, page_number, rendered.width_points)
            if layout.paragraphs:
                logger.info("Page %s : fusion PDFium et Surya.", page_number)
                return fuse_native(
                    base, layout, native, rendered.image, rendered.width_points
                )
        except OcrError:
            base = replace(
                base,
                needs_layout_review=True,
                alerts=("Structure visuelle indisponible.",),
            )
    if not native.raster_regions:
        logger.info("Page %s : extraction PDF native.", page_number)
        return _recover_grids(base, rendered, native)

    scans = []
    with Image.open(BytesIO(rendered.image)) as raster:
        for area in native.raster_regions:
            png = BytesIO()
            with raster.crop((area.left, area.top, area.right, area.bottom)) as crop:
                crop.save(png, "PNG")
            raster_bytes = png.getvalue()
            width = rendered.width_points * (area.right - area.left) / raster.width
            try:
                recognized = (
                    read_surya(raster_bytes, page_number, width)
                    if read_surya is not None
                    else tesseract(raster_bytes, page_number)
                )
            except OcrError:
                logger.warning(
                    "Page %s : zone Surya reprise par Tesseract.", page_number
                )
                recognized = replace(
                    tesseract(raster_bytes, page_number), needs_layout_review=True
                )
            scans.append((area, read_raster_styles(recognized, raster_bytes)))
    logger.info("Page %s : texte natif et %s zone(s) raster.", page_number, len(scans))
    return _recover_grids(merge_raster_regions(base, scans), rendered, native)


def _reconstruct_page(
    page: OcrPage,
    image: bytes,
    figures: tuple[SourceFigure, ...],
    grids: tuple[TableGrid, ...],
    heading: tuple[OcrWord, OcrWord] | None,
) -> OcrPage:
    page_number = page.number
    if heading is not None or figures and grids:
        return _assemble_positioned_page(page, image, figures, grids, heading)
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


def _assemble_positioned_page(
    page: OcrPage,
    image: bytes,
    figures: tuple[SourceFigure, ...],
    grids: tuple[TableGrid, ...],
    heading: tuple[OcrWord, OcrWord] | None,
) -> OcrPage:
    heading_boxes = tuple(word.box for word in heading or () if word.box is not None)
    lines = tuple(
        remaining
        for line in page.lines
        if (
            remaining := tuple(
                word
                for word in line
                if word.box is None
                or all(not box.overlaps(word.box) for box in heading_boxes)
            )
        )
    )
    with Image.open(BytesIO(image)) as raster:
        blocks = reconstruct_tables(lines, grids, raster.width)
    tables = [block for block in blocks or () if isinstance(block, OcrTable)]
    figures = tuple(
        figure
        for figure in figures
        if all(
            table.box is None or not table.box.contains(figure.box) for table in tables
        )
    )
    if blocks is None:
        blocks = tuple(OcrParagraph(line) for line in lines)

    unplaced = iter(
        sorted(figures, key=lambda figure: (figure.box.top, figure.box.left))
    )
    figure = next(unplaced, None)
    ordered: list[OcrParagraph | OcrTable | SourceFigure] = []
    if heading is not None:
        ordered.append(OcrParagraph((heading[1],), "title"))
    for block in blocks:
        if isinstance(block, OcrParagraph):
            words = tuple(
                word
                for word in block.words
                if word.box is None
                or all(not figure.box.contains(word.box) for figure in figures)
            )
            if not words:
                continue
            block = replace(block, words=words)
            top = min(
                (word.box.top for word in words if word.box is not None), default=-1
            )
        else:
            top = block.box.top if block.box is not None else -1
        while figure is not None and figure.box.top < top:
            ordered.append(figure)
            figure = next(unplaced, None)
        ordered.append(block)
    if figure is not None:
        ordered.append(figure)
        ordered.extend(unplaced)
    return replace(
        page,
        figures=figures,
        paragraphs=tuple(ordered),
        printed_number=heading[0].text if heading else None,
    )
