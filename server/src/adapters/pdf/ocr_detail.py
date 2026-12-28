import re
from collections.abc import Callable
from dataclasses import replace
from difflib import SequenceMatcher

from PIL import Image

from src.domain.ocr import OcrParagraph, OcrWord, SourceBox


def _ink_color(raster: Image.Image, box: SourceBox) -> str | None:
    with raster.crop((box.left, box.top, box.right, box.bottom)) as word:
        word.thumbnail((64, 32), Image.Resampling.NEAREST)
        red_count = blue_count = dark = 0
        for red, green, blue in word.getdata():
            if min(red, green, blue) > 126:
                continue
            dark += 1
            red_count += red > green + 42 and red > blue + 38
            blue_count += blue > red + 45
    if dark >= 8 and red_count / dark >= 0.60:
        return "FF0000"
    if dark >= 8 and blue_count / dark >= 0.60:
        return "0070C0"
    return None


def _accepted(old: OcrWord, new: OcrWord) -> bool:
    if new.text == old.text:
        return True
    if any(char.isdigit() or char == "_" for char in old.text + new.text):
        return False
    # A second read may replace a damaged token without rewriting the surrounding phrase.
    before = re.sub(r"[^\w]", "", old.text.casefold())
    after = re.sub(r"[^\w]", "", new.text.casefold())
    return bool(before and after) and (
        before == after
        or (
            not new.uncertain
            and (old.uncertain or old.color is not None)
            and SequenceMatcher(None, before, after).ratio() >= 0.66
        )
    )


def enrich_ocr_paragraph(
    paragraph: OcrParagraph,
    raster: Image.Image,
    read_line: Callable[[SourceBox], tuple[OcrWord, ...]],
) -> OcrParagraph:
    words = color_ocr_words(paragraph.words, raster)
    if paragraph.role != "body" or not any(w.uncertain or w.color for w in words):
        return replace(paragraph, words=words)
    if len(words) < 3 or any(word.box is None for word in words):
        return replace(paragraph, words=words)
    bounds = SourceBox(
        max(0, min(w.box.left for w in words) - 24),
        max(0, min(w.box.top for w in words) - 18),
        min(raster.width, max(w.box.right for w in words) + 24),
        min(raster.height, max(w.box.bottom for w in words) + 18),
    )

    candidates = read_line(bounds)
    if (
        len(candidates) != len(words)
        or sum(w.text != c.text for w, c in zip(words, candidates, strict=True)) > 1
    ):
        return replace(paragraph, words=words)
    return replace(
        paragraph,
        words=tuple(
            replace(old, text=new.text, uncertain=old.uncertain and new.uncertain)
            if _accepted(old, new)
            else old
            for old, new in zip(words, candidates, strict=True)
        ),
    )


def color_ocr_words(
    words: tuple[OcrWord, ...], raster: Image.Image
) -> tuple[OcrWord, ...]:
    return tuple(
        replace(word, color=_ink_color(raster, word.box)) if word.box else word
        for word in words
    )
