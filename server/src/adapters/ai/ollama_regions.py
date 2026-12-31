import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from io import BytesIO

from PIL import Image

from src.adapters.ai.ollama_layout import _box
from src.domain.ocr import OcrPage, OcrParagraph, OcrTable, SourceBox, SourceFigure

logger = logging.getLogger(__name__)
KINDS = {"figure": "figure", "formule": "formula", "reponse": "answer"}
MAX_NEW_ZONES = 4
MAX_VISUAL_CHECKS = 6


@dataclass(frozen=True)
class Region:
    source: SourceFigure
    existing: bool
    text: str = ""


def _area(box: SourceBox) -> int:
    return (box.right - box.left) * (box.bottom - box.top)


def _overlap(first: SourceBox, second: SourceBox) -> int:
    return max(0, min(first.right, second.right) - max(first.left, second.left)) * max(
        0, min(first.bottom, second.bottom) - max(first.top, second.top)
    )


def _candidate(raw, size: tuple[int, int]):
    if not isinstance(raw, dict) or not isinstance(raw.get("type"), str):
        return None
    position = raw.get("position")
    kind = KINDS.get(raw["type"])
    if kind is None or not isinstance(position, list) or len(position) != 4:
        return None
    if any(type(number) is not int or not 0 <= number <= 1000 for number in position):
        return None
    width, height = size
    left, top, right, bottom = position
    if not (
        left + 20 <= right
        and top + 15 <= bottom
        and (right - left) * (bottom - top) <= 460_000
    ):
        return None
    box = SourceBox(
        round(left * width / 1000),
        round(top * height / 1000),
        round(right * width / 1000),
        round(bottom * height / 1000),
    )
    return (box, kind) if box.left < box.right and box.top < box.bottom else None


def _crop(
    raster: Image.Image, box: SourceBox, page_width: float, kind: str
) -> SourceFigure:
    output = BytesIO()
    with raster.crop((box.left, box.top, box.right, box.bottom)) as region:
        region.save(output, "PNG")
    return SourceFigure(
        box, output.getvalue(), page_width * (box.right - box.left) / raster.width, kind
    )


def _ink(figure: SourceFigure) -> bool:
    with Image.open(BytesIO(figure.png)) as region:
        level = region.convert("L")
        level.thumbnail((180, 180))
        low, high = level.getextrema()
        return high - low > 30


def review_visual_regions(
    image: bytes,
    page: OcrPage,
    proposals: list,
    verify: Callable[[list[Region]], str],
) -> OcrPage:
    blocks = list(page.paragraphs or ())
    protected = [
        box
        for block in blocks
        if isinstance(block, OcrParagraph)
        and block.role in ("title", "section", "instruction")
        if (box := _box(block)) is not None
    ]
    occupied = [
        box
        for block in blocks
        if isinstance(block, (OcrTable, SourceFigure))
        if (box := _box(block)) is not None
    ]
    for block in blocks:
        if isinstance(block, OcrParagraph):
            occupied.extend(block.writing_grids)
    review = page.needs_layout_review or len(proposals) > MAX_NEW_ZONES
    checks: list[Region] = []
    with Image.open(BytesIO(image)) as raster:
        width = page.width_points or raster.width * 72 / 300
        for proposal in proposals[:MAX_NEW_ZONES]:
            candidate = _candidate(proposal, raster.size)
            if candidate is None:
                review = True
                continue
            box, kind = candidate
            if any(_overlap(box, text) > _area(text) * 0.15 for text in protected):
                review = True
                continue
            if any(
                _overlap(box, other) > min(_area(box), _area(other)) * 0.55
                for other in occupied
            ):
                continue
            figure = _crop(raster, box, width, kind)
            if not _ink(figure):
                review = True
                continue
            checks.append(Region(figure, existing=False))
            occupied.append(box)
        for block in sorted(
            blocks,
            key=lambda value: (
                0
                if isinstance(value, OcrTable)
                or (isinstance(value, SourceFigure) and value.kind != "figure")
                else 1
            ),
        ):
            if len(checks) >= MAX_VISUAL_CHECKS:
                break
            if isinstance(block, OcrTable) and block.box is not None:
                content = "\n".join(
                    " | ".join(" ".join(w.text for w in cell) for cell in row)
                    for row in block.cells
                )
                checks.append(
                    Region(
                        _crop(raster, block.box, width, "table"),
                        existing=True,
                        text=content[:700],
                    )
                )
            elif isinstance(block, SourceFigure):
                checks.append(Region(block, existing=True))

    if not checks:
        return replace(page, needs_layout_review=review)
    try:
        raw = json.loads(verify(checks))
    except ValueError:
        return replace(page, needs_layout_review=True)
    if not isinstance(raw, dict) or not isinstance(raw.get("zones"), list):
        return replace(page, needs_layout_review=True)
    accepted = {}
    for row in raw["zones"]:
        index = row.get("id") if isinstance(row, dict) else None
        if (
            type(index) is not int
            or not 1 <= index <= len(checks)
            or index in accepted
            or type(row.get("confirmee")) is not bool
        ):
            return replace(page, needs_layout_review=True)
        accepted[index] = row["confirmee"]

    additions = []
    for index, region in enumerate(checks, 1):
        if not accepted.get(index):
            review = True
        elif not region.existing:
            figure = region.source
            after = next(
                (
                    i
                    for i, block in enumerate(blocks)
                    if (bound := _box(block)) and bound.top > figure.box.top
                ),
                len(blocks),
            )
            blocks.insert(after, figure)
            additions.append(figure)
    logger.info(
        "Vision Qwen, page %s : %s zone(s) vérifiée(s), %s ajoutée(s).",
        page.number,
        len(checks),
        len(additions),
    )
    return replace(
        page,
        figures=(*page.figures, *additions),
        paragraphs=tuple(blocks),
        needs_layout_review=review,
    )
