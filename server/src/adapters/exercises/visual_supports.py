"""Preserve local visual relationships within the reading flow of a worksheet."""

from io import BytesIO

from PIL import Image

from src.adapters.ai.ollama_layout import Block, _box
from src.domain.ocr import OcrParagraph, SourceBox, SourceFigure

FRAMED_SUPPORT = "Encadré illustré conservé en image. Vérifier la lisibilité et les aides à la lecture."


def _label(block: Block) -> bool:
    if not isinstance(block, OcrParagraph) or block.role not in ("body", "caption"):
        return False
    text = " ".join(w.text for w in block.words)
    return 0 < len(text) <= 24 and not any(
        mark in text for mark in ("?", "_", ".", ":")
    )


def visual_rows(blocks: tuple[Block, ...]):
    """Only join neighbours that share a horizontal band and do not overlap."""
    start = 0
    while start < len(blocks):
        end = start
        row = []
        while end < len(blocks):
            block = blocks[end]
            box = _box(block)
            if not box or not (
                _label(block)
                or isinstance(block, SourceFigure)
                and block.kind == "figure"
            ):
                break
            if row and (
                box.top >= min(b.bottom for b in row)
                or box.bottom <= max(b.top for b in row)
                or any(b.left < box.right and box.left < b.right for b in row)
            ):
                break
            row.append(box)
            end += 1
        if len(row) >= 2 and any(
            isinstance(b, SourceFigure) for b in blocks[start:end]
        ):
            yield start, end
        start = max(start + 1, end)


def _bounds(boxes):
    return SourceBox(
        min(box.left for box in boxes),
        min(box.top for box in boxes),
        max(box.right for box in boxes),
        max(box.bottom for box in boxes),
    )


def _frame(box, paths, width, height, *, label=None):
    # A page background or the page boundary is not a teaching aid.
    frames = [
        path
        for path in paths
        if path.left * 2 <= box.left + box.right <= path.right * 2
        and path.top * 2 <= box.top + box.bottom <= path.bottom * 2
        and (
            label is None
            or (
                path.left <= label.left
                and label.right <= path.right
                and path.top * 2 <= label.top + label.bottom <= path.bottom * 2
            )
        )
        and path.right - path.left < width * 0.8
        and path.bottom - path.top < height * 0.25
    ]
    return max(
        frames, key=lambda p: (p.right - p.left) * (p.bottom - p.top), default=None
    )


def _framed_row(row, raster, native, width_points, outside):
    figures = [b.box for b in row if isinstance(b, SourceFigure)]
    labels = [_box(b) for b in row if isinstance(b, OcrParagraph)]
    if not labels or not figures:
        return None
    crops = []
    for label in labels:
        candidates = [
            _frame(figure, native.paths, *raster.size, label=label)
            for figure in figures
        ]
        frame = next((p for p in candidates if p), None)
        if not frame:
            return None
        crops.append(_bounds((frame, label)))
    for figure in figures:
        if not any(frame.overlaps(figure) for frame in crops):
            crops.append(_frame(figure, native.paths, *raster.size) or figure)
    for block in outside:
        box = _box(block)
        if box and any(crop.overlaps(box) for crop in crops):
            return None
    bounds = _bounds(crops)
    image = Image.new(
        "RGB", (bounds.right - bounds.left, bounds.bottom - bounds.top), "white"
    )
    for box in crops:
        image.paste(
            raster.crop((box.left, box.top, box.right, box.bottom)),
            (box.left - bounds.left, box.top - bounds.top),
        )
    output = BytesIO()
    image.save(output, "PNG")
    return SourceFigure(
        bounds, output.getvalue(), width_points * image.width / raster.width
    )


def preserve_framed_supports(blocks, raster, native, width_points, alerts):
    """Keep the original ink of enclosed labels, including cursive and pictograms."""
    for start, end in reversed(list(visual_rows(tuple(blocks)))):
        row = blocks[start:end]
        outside = blocks[:start] + blocks[end:]
        preserved = _framed_row(row, raster, native, width_points, outside)
        if preserved:
            blocks[start:end] = [preserved]
            alerts.append(FRAMED_SUPPORT)
