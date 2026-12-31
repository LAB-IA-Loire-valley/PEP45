"""Identify empty handwriting grids by their visible ruling, even in clipped PDF paths."""

import re
from collections import defaultdict
from statistics import median

from PIL import Image

from src.domain.ocr import SourceBox


def _strokes(image: Image.Image):
    """Read the visible strokes, not the bounds of their underlying PDF objects."""
    width, height = image.size
    pixels = image.convert("L").point(lambda value: 255 if value < 222 else 0).tobytes()
    long_line = re.compile(
        rb"\xff{" + str(max(32, round(width * 0.045))).encode() + rb",}"
    )
    lines = defaultdict(list)
    for y in range(height):
        offset = y * width
        for match in long_line.finditer(pixels, offset, offset + width):
            left, right = match.start() - offset, match.end() - offset
            positions = lines[left, right]
            if positions and y == positions[-1][1] + 1:
                positions[-1][1] = y
            else:
                positions.append([y, y])
    for (left, right), positions in lines.items():
        for top, bottom in positions:
            if bottom - top <= max(3, width * 0.004):
                yield SourceBox(left, top, right, bottom + 1)


def _runs(lines, width):
    """Separate repeated horizontal rules from borders and isolated underlines."""
    groups = []
    active = []
    for line in sorted(lines, key=lambda b: (b.top, b.left)):
        active = [g for g in active if line.top - g[-1].top <= width * 0.03]
        for group in reversed(active):
            previous = group[-1]
            if (
                abs(previous.left - line.left) <= max(2, width * 0.003)
                and abs(previous.right - line.right) <= max(2, width * 0.003)
                and max(3, width * 0.002) <= line.top - previous.top <= width * 0.03
            ):
                group.append(line)
                break
        else:
            active.append([line])
            groups.append(active[-1])
    for group in groups:
        if len(group) < 5:
            continue
        gaps = [b.top - a.top for a, b in zip(group, group[1:])]
        step = median(gaps)
        if step < width * 0.003 or max(abs(gap - step) for gap in gaps) > max(
            2, step * 0.25
        ):
            continue
        first, last = group[0], group[-1]
        yield SourceBox(first.left, first.top, first.right, last.bottom), step


def writing_grids(image: Image.Image, text_boxes=()) -> tuple[SourceBox, ...]:
    """A writing grid has close, even rulings, vertical dividers and an empty interior."""
    boxes = []
    for box, step in _runs(_strokes(image), image.width):
        if any(
            box.left < (text.left + text.right) / 2 < box.right
            and box.top < (text.top + text.bottom) / 2 < box.bottom
            for text in text_boxes
        ):
            continue
        pad = max(2, round(step * 0.35))
        area = SourceBox(
            max(0, box.left - 1),
            max(0, box.top - pad),
            min(image.width, box.right + 1),
            min(image.height, box.bottom + pad),
        )
        with image.crop((area.left, area.top, area.right, area.bottom)) as crop:
            ink = crop.convert("L").point(lambda value: 255 if value < 222 else 0)
            # Use an 8-bit projection so partially covered columns retain their density.
            vertical = ink.resize((ink.width, 1), Image.Resampling.BOX)
            dividers = re.findall(rb"[\xb0-\xff]+", vertical.tobytes())
            if len(dividers) >= 3 and sum(map(len, dividers)) < crop.width * 0.25:
                boxes.append(area)
    return tuple(sorted(boxes, key=lambda grid: (grid.top, grid.left)))
