"""Keep source ink and script aligned to the reconstructed text."""

import re
import unicodedata
from collections import Counter
from dataclasses import replace
from difflib import SequenceMatcher
from io import BytesIO

from PIL import Image

from src.domain.ocr import OcrParagraph, OcrTable, OcrWord, SourceSpan

SCRIPT_FONTS = {
    "accès éditions script",
    "belle allure",
    "cursive standard",
    "cursive standard bold",
    "écolier",
    "écolier court",
    "écolier lignes",
    "script cole",
}
REVIEW_SOURCE_INK = "Codes couleur d’origine · vérifier les passages dont la couleur n’a pas pu être alignée."
REVIEW_SOURCE_SCRIPT = "Écriture script · vérifier le modèle sur l’image source."


def script_family(name: str) -> str | None:
    cleaned = _font_key(name)
    for candidate in sorted(SCRIPT_FONTS, key=len, reverse=True):
        canonical = _font_key(candidate)
        if cleaned in {
            canonical,
            canonical + "regular",
            canonical + "normal",
            canonical + "bold",
            canonical + "italic",
        }:
            return candidate
    return None


def _font_key(name):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", name.casefold()))


def word_spans(words):
    offset = 0
    for word in words:
        for span in word.source_spans:
            yield replace(span, start=span.start + offset, end=span.end + offset)
        offset += len(word.text) + 1


def align_spans(text, words):
    original = " ".join(w.text for w in words)
    old_chars = [(i, c) for i, c in enumerate(original) if not c.isspace()]
    new_chars = [(i, c) for i, c in enumerate(text) if not c.isspace()]
    old_ink = "".join(c for _, c in old_chars).replace("’", "'")
    new_ink = "".join(c for _, c in new_chars).replace("’", "'")
    if old_ink != new_ink:
        return ()
    positions = dict(
        (old, new) for (old, _), (new, _) in zip(old_chars, new_chars, strict=True)
    )
    mapped = []
    for span in word_spans(words):
        indexes = [positions[i] for i in range(span.start, span.end) if i in positions]
        if indexes:
            mapped.append(replace(span, start=indexes[0], end=indexes[-1] + 1))
    return tuple(mapped)


def slice_spans(spans, start, end):
    return tuple(
        replace(
            span, start=max(start, span.start) - start, end=min(end, span.end) - start
        )
        for span in spans
        if span.start < end and start < span.end
    )


def corrected_word(words, text):
    original = " ".join(w.text for w in words)
    spans = tuple(word_spans(words))
    if not spans:
        return OcrWord(text, False, words[0].box), False
    stable = []
    # Only retain a complete interval in an unchanged, unambiguous text fragment.
    for old, new, size in SequenceMatcher(
        None, original, text, autojunk=max(len(original), len(text)) > 2048
    ).get_matching_blocks():
        for span in spans:
            if old <= span.start < span.end <= old + size:
                fragment = original[span.start : span.end]
                if original == text or (
                    original.count(fragment) == text.count(fragment) == 1
                ):
                    stable.append(
                        replace(
                            span, start=span.start + new - old, end=span.end + new - old
                        )
                    )
    return OcrWord(text, False, words[0].box, source_spans=tuple(stable)), len(
        stable
    ) < len(spans)


def _raster_ink(image, box):
    left, top = max(0, box.left), max(0, box.top)
    right, bottom = min(image.width, box.right), min(image.height, box.bottom)
    if right - left < 4 or bottom - top < 4:
        return None, False
    pixels = image.load()
    paper = [pixels[x, y] for x in (left, right - 1) for y in (top, bottom - 1)]
    paper_corners = sum(min(rgb) >= 210 and max(rgb) - min(rgb) <= 24 for rgb in paper)
    step = max(1, max(right - left, bottom - top) // 220)
    samples = Counter(
        pixels[x, y] for x in range(left, right, step) for y in range(top, bottom, step)
    )
    colors = Counter(
        {
            rgb: count
            for rgb, count in samples.items()
            if min(rgb) <= 160 and max(rgb) - min(rgb) >= 40
        }
    )
    colored = colors.total()
    if colored < 12:
        return None, False
    dark = sum(
        count
        for rgb, count in samples.items()
        if max(rgb) <= 120 and max(rgb) - min(rgb) < 40
    )
    dominant, _ = colors.most_common(1)[0]
    related = sum(
        count
        for rgb, count in colors.items()
        if max(abs(a - b) for a, b in zip(rgb, dominant, strict=True)) <= 48
    )
    if (
        paper_corners < 3
        or colored > samples.total() * 0.35
        or dark > colored * 0.13
        or related < 0.8 * colored
    ):
        return None, True
    return "%02X%02X%02X" % dominant, False


def read_raster_styles(page, image):
    uncertain = False
    inspected = False
    with Image.open(BytesIO(image)) as source, source.convert("RGB") as raster:
        checked = {}

        def annotate(word):
            nonlocal uncertain, inspected
            if word.box is None or not word.text.strip() or word.source_spans:
                return word
            inspected = True
            if word.box not in checked:
                checked[word.box] = _raster_ink(raster, word.box)
            color, mixed = checked[word.box]
            uncertain |= mixed
            return (
                replace(
                    word,
                    source_spans=(
                        SourceSpan(0, len(word.text), color, origin="raster"),
                    ),
                )
                if color
                else word
            )

        def blocks(content):
            for block in content:
                if isinstance(block, OcrParagraph):
                    block = replace(block, words=tuple(map(annotate, block.words)))
                elif isinstance(block, OcrTable):
                    block = replace(
                        block,
                        cells=tuple(
                            tuple(tuple(map(annotate, cell)) for cell in row)
                            for row in block.cells
                        ),
                    )
                yield block

        paragraphs = (
            tuple(blocks(page.paragraphs)) if page.paragraphs is not None else None
        )
        lines = tuple(tuple(map(annotate, line)) for line in page.lines)
    alerts = (*page.alerts, REVIEW_SOURCE_INK) if uncertain else page.alerts
    return replace(
        page,
        paragraphs=paragraphs,
        lines=lines,
        alerts=alerts,
        raster_text=inspected or page.raster_text,
    )
