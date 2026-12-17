from contextlib import closing
from dataclasses import dataclass, replace

from pypdfium2 import PdfBitmap, PdfiumError, PdfPage
from pypdfium2.raw import (
    FPDF_PAGEOBJ_IMAGE,
    FPDF_PAGEOBJ_PATH,
    FPDF_PAGEOBJ_TEXT,
    FPDF_TEXTRENDERMODE_CLIP,
    FPDF_TEXTRENDERMODE_INVISIBLE,
    FPDFTextObj_GetTextRenderMode,
)

from src.adapters.pdf_source_emphasis import char_indexes, native_emphasis
from src.domain.ocr import (
    OcrPage,
    OcrParagraph,
    OcrWord,
    SourceBox,
    SourceFigure,
)


@dataclass(frozen=True)
class NativeLayer:
    lines: tuple[tuple[OcrWord, ...], ...]
    raster_regions: tuple[SourceBox, ...]
    paths: tuple[SourceBox, ...] = ()


def read_native_layer(
    page: PdfPage,
    bitmap: PdfBitmap,
    figures: tuple[SourceFigure, ...],
    *,
    detect_emphasis: bool = False,
) -> NativeLayer:
    coordinates = bitmap.get_posconv(page)
    words = []
    regions = []
    paths = []
    styled = []
    with closing(page.get_textpage()) as textpage:
        for item in page.get_objects(
            filter=[FPDF_PAGEOBJ_TEXT, FPDF_PAGEOBJ_IMAGE, FPDF_PAGEOBJ_PATH],
            textpage=textpage,
            max_depth=1,
        ):
            left, bottom, right, top = item.get_bounds()
            x1, y1 = coordinates.to_bitmap(left, bottom)
            x2, y2 = coordinates.to_bitmap(right, top)
            box = SourceBox(
                max(0, min(x1, x2)),
                max(0, min(y1, y2)),
                min(bitmap.width, max(x1, x2)),
                min(bitmap.height, max(y1, y2)),
            )
            if item.type == FPDF_PAGEOBJ_PATH:
                if box.left < box.right and box.top <= box.bottom:
                    paths.append(box)
                continue
            if box.left >= box.right or box.top >= box.bottom:
                continue
            if item.type == FPDF_PAGEOBJ_IMAGE:
                if (box.right - box.left) * (
                    box.bottom - box.top
                ) > bitmap.width * bitmap.height * 0.16:
                    regions.append(box)
                continue
            if FPDFTextObj_GetTextRenderMode(item) in (
                FPDF_TEXTRENDERMODE_INVISIBLE,
                FPDF_TEXTRENDERMODE_CLIP,
            ):
                continue
            try:
                text = item.extract().strip()
            except (PdfiumError, UnicodeError):
                text = "\ufffd"
            if not text:
                continue
            if "\ufffd" in text or any(not char.isprintable() for char in text):
                if not any(figure.box.contains(box) for figure in figures):
                    margin = max(3, (box.bottom - box.top) // 3)
                    regions.append(
                        SourceBox(
                            max(0, box.left - margin),
                            max(0, box.top - margin),
                            min(bitmap.width, box.right + margin),
                            min(bitmap.height, box.bottom + margin),
                        )
                    )
            else:
                word = OcrWord(text, False, box)
                if detect_emphasis:
                    styled.append((word, item))
                else:
                    words.append(word)
        if styled:
            indexes = char_indexes(textpage) if paths else {}
            for word, item in styled:
                words.extend(
                    native_emphasis(word, item, textpage, coordinates, paths, indexes)
                )
    regions = tuple(sorted(set(regions), key=lambda box: (box.top, box.left)))
    return NativeLayer(
        _lines(words),
        tuple(
            box
            for box in regions
            if not any(other != box and other.contains(box) for other in regions)
        ),
        tuple(paths),
    )


def _lines(words: list[OcrWord]) -> tuple[tuple[OcrWord, ...], ...]:
    rows: list[list[OcrWord]] = []
    for word in sorted(words, key=lambda value: (value.box.bottom, value.box.left)):
        box = word.box
        if rows and abs(rows[-1][0].box.bottom - box.bottom) <= max(
            3, (box.bottom - box.top) * 0.45
        ):
            rows[-1].append(word)
        else:
            rows.append([word])
    lines = []
    for row in rows:
        ordered = sorted(row, key=lambda word: word.box.left)
        segment = [ordered[0]]
        for word in ordered[1:]:
            previous = segment[-1].box
            if word.box.left - previous.right > 2.5 * (previous.bottom - previous.top):
                lines.append(tuple(segment))
                segment = []
            segment.append(word)
        lines.append(tuple(segment))
    return tuple(lines)


def merge_raster_regions(
    native: OcrPage, scans: list[tuple[SourceBox, OcrPage]]
) -> OcrPage:
    blocks = list(native.paragraphs or ())
    native_positions: dict[str, list[SourceBox]] = {}
    for block in blocks:
        if isinstance(block, OcrParagraph):
            native_positions.setdefault(_text(block), []).extend(
                word.box for word in block.words if word.box is not None
            )
    review = native.needs_layout_review
    for area, scan in scans:
        review |= scan.needs_layout_review
        scanned_blocks = (
            scan.paragraphs
            if scan.paragraphs is not None
            else tuple(OcrParagraph(line) for line in scan.lines)
        )
        for block in scanned_blocks:
            if isinstance(block, OcrParagraph):
                block = replace(
                    block,
                    words=tuple(
                        replace(word, box=_shift(word.box, area)) if word.box else word
                        for word in block.words
                    ),
                )
                if any(
                    anchor.overlaps(word.box)
                    for anchor in native_positions.get(_text(block), ())
                    for word in block.words
                    if word.box is not None
                ):
                    continue
            else:
                if block.box is not None:
                    block = replace(block, box=_shift(block.box, area))
                if isinstance(block, SourceFigure) and any(
                    isinstance(previous, SourceFigure)
                    and _same_region(previous.box, block.box)
                    for previous in blocks
                ):
                    continue
            blocks.append(block)

    def order(block):
        if isinstance(block, OcrParagraph):
            if block.role == "title" and block in (native.paragraphs or ()):
                return (-2, 0)
            return min(
                ((word.box.top, word.box.left) for word in block.words if word.box),
                default=(-1, 0),
            )
        return (block.box.top, block.box.left) if block.box else (-1, 0)

    blocks.sort(key=order)
    return replace(
        native,
        paragraphs=tuple(blocks),
        lines=tuple(block.words for block in blocks if isinstance(block, OcrParagraph)),
        figures=tuple(block for block in blocks if isinstance(block, SourceFigure)),
        needs_layout_review=review,
    )


def _shift(box: SourceBox, offset: SourceBox) -> SourceBox:
    return SourceBox(
        box.left + offset.left,
        box.top + offset.top,
        box.right + offset.left,
        box.bottom + offset.top,
    )


def _text(paragraph: OcrParagraph) -> str:
    return " ".join(" ".join(word.text for word in paragraph.words).casefold().split())


def _same_region(first: SourceBox, second: SourceBox) -> bool:
    overlap = max(
        0, min(first.right, second.right) - max(first.left, second.left)
    ) * max(0, min(first.bottom, second.bottom) - max(first.top, second.top))
    return overlap >= 0.75 * max(
        (first.right - first.left) * (first.bottom - first.top),
        (second.right - second.left) * (second.bottom - second.top),
    )
