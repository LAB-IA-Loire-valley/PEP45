from collections.abc import Callable, Iterator
from ctypes import byref, c_int, c_uint
from io import BytesIO

from PIL.Image import Image
from pypdfium2 import PdfBitmap, PdfPage
from pypdfium2.raw import (
    FPDF_PAGEOBJ_IMAGE,
    FPDF_PAGEOBJ_PATH,
    FPDF_PAGEOBJ_TEXT,
    FPDF_TEXTRENDERMODE_CLIP,
    FPDF_TEXTRENDERMODE_INVISIBLE,
    FPDFPageObj_GetDashCount,
    FPDFPageObj_GetFillColor,
    FPDFPageObj_GetStrokeColor,
    FPDFPath_GetDrawMode,
    FPDFTextObj_GetTextRenderMode,
)

from src.domain.ocr import SourceBox, SourceFigure


def _solid_ink(path, get_color, *, light: bool) -> bool:
    channels = [c_uint() for _ in range(4)]
    if not get_color(path, *(byref(channel) for channel in channels)):
        return False
    red, green, blue, alpha = (channel.value for channel in channels)
    if alpha < 240:
        return False
    if light:
        return (red * 299 + green * 587 + blue * 114) >= 184_000
    return max(red, green, blue) <= 144


def _spaces_between_text(
    panel: SourceBox, text: list[SourceBox], inset: int
) -> Iterator[SourceBox]:
    left, right = panel.left + inset, panel.right - inset
    top, bottom = panel.top + inset, panel.bottom - inset
    for line in sorted(text, key=lambda box: box.top):
        if not panel.overlaps(line) or line.right - line.left < (right - left) * 0.1:
            continue
        if line.top > top:
            yield SourceBox(left, top, right, min(line.top, bottom))
        top = max(top, line.bottom + inset // 3)
        if top >= bottom:
            return
    yield SourceBox(left, top, right, bottom)


def _drawing_regions(
    page: PdfPage,
    page_box: SourceBox,
    to_device: Callable[[tuple[float, float, float, float]], SourceBox],
    text: list[SourceBox],
) -> Iterator[SourceBox]:
    panels: list[SourceBox] = []
    strokes: list[SourceBox] = []
    width, height = page_box.right, page_box.bottom
    for path in page.get_objects(filter=[FPDF_PAGEOBJ_PATH], max_depth=1):
        box = to_device(path.get_bounds())
        w, h = box.right - box.left, box.bottom - box.top
        if min(w, h) < width * 0.015 or not page_box.contains(box):
            continue
        fill_mode, stroked = c_int(), c_int()
        if not FPDFPath_GetDrawMode(path, byref(fill_mode), byref(stroked)):
            continue
        if (
            fill_mode.value
            and w >= width * 0.25
            and height * 0.08 <= h <= height * 0.75
            and (w <= width * 0.94 or h <= height * 0.32)
            and _solid_ink(path, FPDFPageObj_GetFillColor, light=True)
        ):
            panels.append(box)
        if stroked.value and _solid_ink(path, FPDFPageObj_GetStrokeColor, light=False):
            strokes.append(box)

    # Bounded backgrounds and drawing strokes identify exercise regions.
    for panel in panels:
        inset = max(
            2, round(min(panel.right - panel.left, panel.bottom - panel.top) * 0.022)
        )
        for space in _spaces_between_text(panel, text, inset):
            ink = [stroke for stroke in strokes if space.contains(stroke)]
            if not ink:
                continue
            if panel.right - panel.left > width * 0.94:
                # Bleed to the page edge is decorative. Keep the drawing and its
                # nearby labels without pulling a footer into the exercise.
                space = SourceBox(
                    max(space.left, min(stroke.left for stroke in ink) - 3 * inset),
                    space.top,
                    min(space.right, max(stroke.right for stroke in ink) + 3 * inset),
                    space.bottom,
                )
            yield space


def _dotted_response_regions(
    page: PdfPage,
    page_box: SourceBox,
    to_device: Callable[[tuple[float, float, float, float]], SourceBox],
    text: list[SourceBox],
) -> Iterator[SourceBox]:
    width = page_box.right
    rows: list[list[SourceBox]] = []
    dashed = (
        to_device(path.get_bounds())
        for path in page.get_objects(filter=[FPDF_PAGEOBJ_PATH], max_depth=1)
        if FPDFPageObj_GetDashCount(path) > 0
    )
    for box in sorted(dashed, key=lambda mark: mark.top):
        if not (
            width * 0.045 <= box.right - box.left <= width * 0.25
            and box.bottom - box.top <= width * 0.003
            and page_box.contains(box)
        ):
            continue
        if rows and box.top - rows[-1][0].top <= width * 0.004:
            rows[-1].append(box)
        else:
            rows.append([box])

    tolerance = width * 0.028
    padding = max(2, round(width * 0.008))
    for marks in rows:
        if len(marks) < 2:
            continue
        left, right = (
            min(mark.left for mark in marks),
            max(mark.right for mark in marks),
        )
        baseline = marks[0].bottom
        fragments = [
            word
            for word in text
            if left - width * 0.16 <= word.left <= right + tolerance
            and abs(word.bottom - baseline) <= tolerance
            and word.bottom - word.top <= width * 0.07
        ]
        if not fragments:
            continue
        # A gap is empty at its centre. Ignore dotted rules painted under text.
        if any(
            word.left < (mark.left + mark.right) / 2 < word.right
            for word in fragments
            for mark in marks
        ):
            continue
        bounds = (*marks, *fragments)
        yield SourceBox(
            max(0, min(box.left for box in bounds) - padding),
            max(0, min(box.top for box in bounds) - padding),
            min(width, max(box.right for box in bounds) + padding),
            min(page_box.bottom, max(box.bottom for box in bounds) + padding),
        )


def extract_isolated_figures(
    page: PdfPage, bitmap: PdfBitmap, raster: Image
) -> tuple[SourceFigure, ...]:
    """Capture isolated images and bounded drawing areas on pages with PDF text."""
    coordinates = bitmap.get_posconv(page)

    def device_box(bounds: tuple[float, float, float, float]) -> SourceBox:
        left, bottom, right, top = bounds
        x1, y1 = coordinates.to_bitmap(left, bottom)
        x2, y2 = coordinates.to_bitmap(right, top)
        return SourceBox(min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))

    text_boxes = [
        device_box(text.get_bounds())
        for text in page.get_objects(filter=[FPDF_PAGEOBJ_TEXT], max_depth=1)
        if FPDFTextObj_GetTextRenderMode(text)
        not in (FPDF_TEXTRENDERMODE_INVISIBLE, FPDF_TEXTRENDERMODE_CLIP)
    ]
    if not text_boxes:
        return ()

    page_box = SourceBox(0, 0, raster.width, raster.height)
    regions: list[SourceBox] = []
    for image in page.get_objects(filter=[FPDF_PAGEOBJ_IMAGE], max_depth=1):
        bounds = device_box(image.get_bounds())
        if (
            bounds in regions
            or bounds.left >= bounds.right
            or bounds.top >= bounds.bottom
            or not page_box.contains(bounds)
            or any(bounds.overlaps(text_box) for text_box in text_boxes)
        ):
            continue
        regions.append(bounds)
    for bounds in (
        *_drawing_regions(page, page_box, device_box, text_boxes),
        *_dotted_response_regions(page, page_box, device_box, text_boxes),
    ):
        if not any(bounds.overlaps(region) for region in regions):
            regions.append(bounds)

    results: list[SourceFigure] = []
    for bounds in regions:
        with raster.crop(
            (bounds.left, bounds.top, bounds.right, bounds.bottom)
        ) as region:
            png = BytesIO()
            region.save(png, format="PNG")
        rendered_width = (bounds.right - bounds.left) / raster.width
        results.append(
            SourceFigure(bounds, png.getvalue(), rendered_width * page.get_width())
        )
    return tuple(results)
