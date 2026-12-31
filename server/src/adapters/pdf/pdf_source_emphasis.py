"""Read emphasis encoded by fonts and horizontal paths in a native PDF."""

import re
from collections import defaultdict
from ctypes import c_void_p, cast, create_string_buffer
from dataclasses import replace

from pypdfium2 import PdfiumError, raw

from src.domain.ocr import OcrWord, SourceBox

_BOLD_FONT = re.compile(r"bold|heavy|black|demi|gras", re.IGNORECASE)
_REGULAR_FONT = re.compile(
    r"(?:^|[-, ])(?:regular|roman|normal|book|light|italic|oblique)$|"
    r"^(?:Helvetica|Courier|Arial|Times-Roman)$",
    re.IGNORECASE,
)


def font_bold(item) -> bool | None:
    font = raw.FPDFTextObj_GetFont(item)
    if not font:
        return None
    size = raw.FPDFFont_GetBaseFontName(font, None, 0)
    name = create_string_buffer(size)
    if size:
        raw.FPDFFont_GetBaseFontName(font, name, size)
    family = name.value.decode(errors="replace").rsplit("+", 1)[-1]
    weight = raw.FPDFFont_GetWeight(font)
    if _BOLD_FONT.search(family):
        return True
    if weight > 0:
        return weight >= 600
    return False if _REGULAR_FONT.search(family) else None


def char_indexes(textpage):
    indexes = defaultdict(list)
    for index in range(textpage.count_chars()):
        item = cast(raw.FPDFText_GetTextObject(textpage, index), c_void_p).value
        if item is not None:
            char = raw.FPDFText_GetUnicode(textpage, index)
            if 0 < char <= 0x10FFFF:
                indexes[item].append((chr(char), index))
    return indexes


def native_emphasis(word, item, textpage, coordinates, rules, indexes):
    bold = font_bold(item)
    matrix = item.get_matrix()
    if abs(matrix.b) > 0.1 or abs(matrix.c) > 0.1:
        return [replace(word, source_bold=bold)]
    box = word.box
    assert box is not None
    baseline = coordinates.to_bitmap(matrix.e, matrix.f)[1]
    height = box.bottom - box.top
    candidates = [
        rule
        for rule in rules
        if baseline - height * 0.1
        <= (rule.top + rule.bottom) / 2
        <= baseline + height * 0.35
        and rule.bottom - rule.top <= height * 0.18
        and rule.left < box.right
        and rule.right > box.left
    ]
    if not candidates:
        return [replace(word, source_bold=bold, source_underline=False)]
    glyphs = indexes.get(cast(item.raw, c_void_p).value, ())
    source = "".join(char for char, _ in glyphs)
    if source.strip() != word.text:
        return [replace(word, source_bold=bold)]

    parts = []
    for token in re.finditer(r"\S+", source):
        try:
            bounds = [
                textpage.get_charbox(index)
                for _, index in glyphs[token.start() : token.end()]
            ]
        except PdfiumError:
            return [replace(word, source_bold=bold)]
        left = min(rect[0] for rect in bounds)
        right = max(rect[2] for rect in bounds)
        x1 = coordinates.to_bitmap(left, matrix.f)[0]
        x2 = coordinates.to_bitmap(right, matrix.f)[0]
        if x1 >= x2:
            return [replace(word, source_bold=bold)]
        token_box = SourceBox(x1, box.top, x2, box.bottom)
        width = x2 - x1
        overlaps = [
            max(0, min(rule.right, x2) - max(rule.left, x1)) / width
            for rule in candidates
        ]
        overlap = max(overlaps)
        underlined = True if overlap >= 0.8 else (False if overlap <= 0.15 else None)
        parts.append(
            OcrWord(
                token[0],
                False,
                token_box,
                source_bold=bold,
                source_underline=underlined,
            )
        )

    # Keep the original text object when the detected marks do not vary within it.
    if len({part.source_underline for part in parts}) == 1:
        return [
            replace(word, source_bold=bold, source_underline=parts[0].source_underline)
        ]
    return parts or [replace(word, source_bold=bold)]
