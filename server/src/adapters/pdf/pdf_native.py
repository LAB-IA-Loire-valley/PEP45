from contextlib import closing
from ctypes import byref, c_uint, c_void_p, cast, create_string_buffer
from dataclasses import dataclass, field, replace

from pypdfium2 import PdfBitmap, PdfiumError, PdfPage, raw
from pypdfium2.raw import (
    FPDF_PAGEOBJ_IMAGE,
    FPDF_PAGEOBJ_PATH,
    FPDF_PAGEOBJ_TEXT,
    FPDF_TEXTRENDERMODE_CLIP,
    FPDF_TEXTRENDERMODE_INVISIBLE,
    FPDFTextObj_GetTextRenderMode,
)

from src.adapters.pdf.pdf_source_emphasis import char_indexes, native_emphasis
from src.adapters.reading.source_reading import script_family
from src.adapters.reading.spacing import close_overlapping_letters
from src.domain.ocr import (
    OcrPage,
    OcrParagraph,
    OcrWord,
    SourceBox,
    SourceFigure,
    SourceSpan,
)


@dataclass(frozen=True)
class NativeLayer:
    lines: tuple[tuple[OcrWord, ...], ...]
    raster_regions: tuple[SourceBox, ...]
    paths: tuple[SourceBox, ...] = ()
    symbols: tuple[SourceBox, ...] = ()
    glyph_bounds: dict[OcrWord, tuple[tuple[int, int], ...]] = field(
        default_factory=dict
    )


def _glyph_bounds(textpage, coordinates, lines, ranges):
    """Keep transient ink positions only when the glyph sequence matches the word."""
    bounds = {}
    for line in lines:
        for word in line:
            if word not in ranges:
                continue
            start, end = ranges[word]
            if end - start > 2 * len(word.text) + 8:
                continue
            letters = []
            positions = []
            try:
                for index in range(start, end + 1):
                    char = chr(raw.FPDFText_GetUnicode(textpage, index))
                    if char.isspace():
                        continue
                    x1, bottom, x2, _ = textpage.get_charbox(index)
                    left = coordinates.to_bitmap(x1, bottom)[0]
                    right = coordinates.to_bitmap(x2, bottom)[0]
                    if right <= left:
                        break
                    letters.append(char)
                    positions.append((left, right))
            except (PdfiumError, ValueError):
                continue
            if "".join(letters) == "".join(word.text.split()):
                bounds[word] = tuple(positions)
    return bounds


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
    symbols = []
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
                if len(text) == 1 and _font_family(item).lower().startswith(
                    ("wingdings", "webdings")
                ):
                    symbols.append(box)
                styled.append((OcrWord(text, False, box), item))
        ranges = {}
        if styled:
            indexes = char_indexes(textpage)
            for word, item in styled:
                parts = (
                    native_emphasis(word, item, textpage, coordinates, paths, indexes)
                    if detect_emphasis
                    else (word,)
                )
                glyphs = indexes.get(cast(item.raw, c_void_p).value, ())
                source = "".join(char for char, _ in glyphs)
                offset = 0
                for part in parts:
                    span = _source_style(item, len(part.text))
                    if span:
                        part = replace(part, source_spans=(span,))
                    start = (
                        source.find(part.text, offset)
                        if source.strip() == word.text
                        else -1
                    )
                    if start != -1:
                        offset = start + len(part.text)
                        ranges[part] = (glyphs[start][1], glyphs[offset - 1][1])
                    words.append(part)
        lines = _lines(words, ranges)
        glyph_bounds = _glyph_bounds(textpage, coordinates, lines, ranges)
    corrected = {
        word: close_overlapping_letters(word, glyphs)
        for word, glyphs in glyph_bounds.items()
    }
    lines = tuple(tuple(corrected.get(word, word) for word in row) for row in lines)
    glyph_bounds = {corrected[word]: glyphs for word, glyphs in glyph_bounds.items()}
    regions = tuple(sorted(set(regions), key=lambda box: (box.top, box.left)))
    return NativeLayer(
        lines,
        tuple(
            box
            for box in regions
            if not any(other != box and other.contains(box) for other in regions)
        ),
        tuple(paths),
        tuple(symbols),
        glyph_bounds,
    )


def _font_family(item) -> str:
    font = raw.FPDFTextObj_GetFont(item.raw)
    if font:
        length_needed = raw.FPDFFont_GetFamilyName(font, None, 0)
        if 0 < length_needed <= 512:
            buffer = create_string_buffer(length_needed)
            raw.FPDFFont_GetFamilyName(font, buffer, length_needed)
            return buffer.value.decode(errors="replace").rsplit("+", 1)[-1]
    return ""


def _source_style(item, length):
    red, green, blue, alpha = (c_uint() for _ in range(4))
    color = None
    if (
        raw.FPDFPageObj_GetFillColor(
            item.raw, byref(red), byref(green), byref(blue), byref(alpha)
        )
        and alpha.value == 255
    ):
        rgb = red.value, green.value, blue.value
        if max(rgb) - min(rgb) >= 16 or 65 <= max(rgb) < 225:
            color = "%02X%02X%02X" % rgb
    name = _font_family(item)
    family = name if script_family(name) else None
    return SourceSpan(0, length, color, family) if color or family else None


def _merge_fragments(first, second):
    width = len(first.text)
    left, right = first.box, second.box
    return replace(
        first,
        text=first.text + second.text,
        box=SourceBox(
            left.left,
            min(left.top, right.top),
            max(left.right, right.right),
            max(left.bottom, right.bottom),
        ),
        source_bold=first.source_bold
        if first.source_bold == second.source_bold
        else None,
        source_underline=first.source_underline
        if first.source_underline == second.source_underline
        else None,
        source_spans=first.source_spans
        + tuple(
            replace(s, start=s.start + width, end=s.end + width)
            for s in second.source_spans
        ),
    )


def _lines(words: list[OcrWord], ranges) -> tuple[tuple[OcrWord, ...], ...]:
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
            gap = word.box.left - previous.right
            height = previous.bottom - previous.top
            if gap > 2.5 * height:
                lines.append(tuple(segment))
                segment = []
            elif gap <= height * 0.35:
                prior = ranges.get(segment[-1])
                current = ranges.get(word)
                if prior and current and prior[1] + 1 == current[0]:
                    merged = _merge_fragments(segment[-1], word)
                    ranges[merged] = prior[0], current[1]
                    segment[-1] = merged
                    continue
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
    alerts = list(native.alerts)
    raster_text = native.raster_text
    for area, scan in scans:
        review |= scan.needs_layout_review
        alerts.extend(scan.alerts)
        raster_text |= scan.raster_text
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
        alerts=tuple(dict.fromkeys(alerts)),
        raster_text=raster_text,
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
