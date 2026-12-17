"""Conservative visual evidence for pedagogical marks in raster text."""

from dataclasses import replace
from io import BytesIO
from statistics import median

from PIL import Image

from src.domain.ocr import OcrPage, OcrParagraph, OcrWord, SourceBox


def add_raster_emphasis(page: OcrPage, image: bytes) -> OcrPage:
    with Image.open(BytesIO(image)) as original, original.convert("L") as gray:
        if page.paragraphs is not None:
            blocks = tuple(
                replace(block, words=_classify(gray, block.words))
                if isinstance(block, OcrParagraph)
                else block
                for block in page.paragraphs
            )
            return replace(
                page,
                paragraphs=blocks,
                lines=tuple(
                    block.words for block in blocks if isinstance(block, OcrParagraph)
                ),
            )
        return replace(page, lines=tuple(_classify(gray, line) for line in page.lines))


def _classify(gray: Image.Image, words: tuple[OcrWord, ...]) -> tuple[OcrWord, ...]:
    classified = list(words)
    weights = []
    for i, word in enumerate(words):
        box = word.box
        if (
            box is None
            or word.uncertain
            or not any(c.isalpha() for c in word.text)
            or not (
                0 <= box.left < box.right <= gray.width
                and 0 <= box.top < box.bottom <= gray.height
            )
        ):
            continue
        if word.source_underline is None and len(word.text.split()) == 1:
            classified[i] = replace(word, source_underline=_underline(gray, box))
        if (
            word.source_bold is None
            and len(word.text.strip(".,;:!?")) >= 2
            and len(word.text.split()) == 1
        ):
            if (weight := _stroke_width(gray, box)) is not None:
                weights.append((weight, i))
    weights.sort()
    # OCR boxes do not carry a font weight. Only use a clear gap between groups
    # with comparable stroke widths and several words on the weakest side.
    gaps = [(weights[i][0] / weights[i - 1][0], i) for i in range(2, len(weights))]
    if gaps and len(weights) == sum(
        word.source_bold is None and any(c.isalnum() for c in word.text)
        for word in words
    ):
        ratio, split = max(gaps)
        if (
            ratio >= 1.45
            and weights[split - 1][0] <= weights[0][0] * 1.35
            and weights[-1][0] <= weights[split][0] * 1.35
        ):
            for rank, (_, i) in enumerate(weights):
                classified[i] = replace(classified[i], source_bold=rank >= split)
    return tuple(classified)


def _underline(gray: Image.Image, box: SourceBox) -> bool | None:
    height = box.bottom - box.top
    width = box.right - box.left
    if height < 12 or width < 18:
        return None
    margin = max(2, round(height * 0.26))
    with gray.crop(
        (
            max(0, box.left - margin),
            max(box.top, box.bottom - margin),
            min(gray.width, box.right + margin),
            min(gray.height, box.bottom + margin),
        )
    ) as strip:
        pixels = strip.load()
        start = min(margin, box.left)
        stop = start + width
        for y in range(strip.height):
            cover = sum(pixels[x, y] < 112 for x in range(start, stop))
            if cover >= width * 0.86:
                extension = sum(pixels[x, y] < 112 for x in range(start))
                extension += sum(pixels[x, y] < 112 for x in range(stop, strip.width))
                if extension <= margin:
                    return True
                return None
    return False


def _stroke_width(gray: Image.Image, box: SourceBox) -> float | None:
    height = box.bottom - box.top
    if height < 15:
        return None
    y0 = box.top + round(height * 0.2)
    y1 = box.bottom - round(height * 0.2)
    with gray.crop((box.left, y0, box.right, y1)) as sample:
        pixels = sample.load()
        lengths = []
        for y in range(sample.height):
            run = 0
            for x in range(sample.width + 1):
                if x < sample.width and pixels[x, y] < 112:
                    run += 1
                else:
                    if 0 < run <= height * 0.28:
                        lengths.append(run)
                    run = 0
    return median(lengths) if len(lengths) >= 20 else None
