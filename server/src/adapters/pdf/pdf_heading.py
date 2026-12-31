from contextlib import closing

from pypdfium2 import PdfBitmap, PdfiumError, PdfPage
from pypdfium2.raw import (
    FPDF_PAGEOBJ_TEXT,
    FPDF_TEXTRENDERMODE_CLIP,
    FPDF_TEXTRENDERMODE_INVISIBLE,
    FPDFTextObj_GetTextRenderMode,
)

from src.domain.ocr import OcrWord, SourceBox


def printed_footer_label(text: str) -> str | None:
    text = text.strip()
    return text if text.isascii() and text.isdecimal() and len(text) <= 4 else None


def native_numbered_heading(
    page: PdfPage, bitmap: PdfBitmap
) -> tuple[OcrWord, OcrWord] | None:
    """Find a dominant title and a nearby lesson number in the native text."""
    coordinates = bitmap.get_posconv(page)
    words = []
    with closing(page.get_textpage()) as textpage:
        for obj in page.get_objects(
            filter=[FPDF_PAGEOBJ_TEXT], textpage=textpage, max_depth=1
        ):
            if FPDFTextObj_GetTextRenderMode(obj) in (
                FPDF_TEXTRENDERMODE_INVISIBLE,
                FPDF_TEXTRENDERMODE_CLIP,
            ):
                continue
            left, bottom, right, top = obj.get_bounds()
            x1, y1 = coordinates.to_bitmap(left, bottom)
            x2, y2 = coordinates.to_bitmap(right, top)
            box = SourceBox(min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
            if not (0 <= box.top < bitmap.height * 0.22 and box.bottom > box.top):
                continue
            try:
                text = obj.extract().strip()
            except (PdfiumError, UnicodeError):
                continue
            if (
                text
                and "\ufffd" not in text
                and all(char.isprintable() for char in text)
            ):
                words.append(OcrWord(text, False, box))

    titles = sorted(
        (word for word in words if any(char.isalpha() for char in word.text)),
        key=lambda word: word.box.bottom - word.box.top,
        reverse=True,
    )
    if not titles:
        return None
    title = titles[0]
    box = title.box
    height = box.bottom - box.top
    if height < bitmap.height * 0.013:
        return None
    numbers = [
        word
        for word in words
        if word.text.isascii()
        and word.text.isdigit()
        and len(word.text) <= 4
        and (
            0 <= box.left - word.box.right <= height * 2.5
            and abs(word.box.top - box.top) <= height * 0.65
            or 0 <= box.top - word.box.bottom <= height * 1.5
            and box.left <= (word.box.left + word.box.right) / 2 <= box.right
        )
    ]
    if len(numbers) != 1:
        return None
    fragments = [title]
    for word in sorted(titles[1:], key=lambda term: term.box.left):
        prior = fragments[-1].box
        if (
            -height * 0.1 <= word.box.left - prior.right <= height * 1.25
            and abs(word.box.bottom - box.bottom) <= height * 0.25
            and word.box.bottom - word.box.top >= height * 0.5
        ):
            fragments.append(word)
    title_box = SourceBox(
        box.left,
        min(part.box.top for part in fragments),
        fragments[-1].box.right,
        max(part.box.bottom for part in fragments),
    )
    title_text = " ".join(part.text for part in fragments)
    return numbers[0], OcrWord(title_text, False, title_box)
