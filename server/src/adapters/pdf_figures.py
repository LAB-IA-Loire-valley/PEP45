from collections.abc import Callable, Iterator
from ctypes import byref, c_int, c_uint
from io import BytesIO

from PIL.Image import Image, Resampling
from pypdfium2 import PdfBitmap, PdfPage
from pypdfium2.raw import (
    FPDF_PAGEOBJ_IMAGE,
    FPDF_PAGEOBJ_PATH,
    FPDF_PAGEOBJ_TEXT,
    FPDF_TEXTRENDERMODE_CLIP,
    FPDF_TEXTRENDERMODE_INVISIBLE,
    FPDFPageObj_GetFillColor,
    FPDFPageObj_GetStrokeColor,
    FPDFPath_GetDrawMode,
    FPDFTextObj_GetTextRenderMode,
)
from src.domain.ocr import SourceBox, SourceFigure, SourceVisual

SOURCE_VISUAL_MAX_EDGE = 1800


def capture_source_visual(raster: Image) -> SourceVisual:
    with raster.convert("RGB") as image:
        image.thumbnail(
            (SOURCE_VISUAL_MAX_EDGE, SOURCE_VISUAL_MAX_EDGE), Resampling.LANCZOS
        )
        output = BytesIO()
        image.save(output, format="JPEG", quality=90, subsampling=0)
        return SourceVisual(output.getvalue(), image.width, image.height)


def _solid_ink(path, get_color, *, light: bool) -> bool:
    channels = [c_uint() for _ in range(4)]
    if not get_color(path, *(byref(channel) for channel in channels)):
        return False
    red, green, blue, alpha = (channel.value for channel in channels)
    if alpha < 240:
        return False
    return min(red, green, blue) >= 245 if light else max(red, green, blue) <= 144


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
            and width * 0.25 <= w <= width * 0.94
            and height * 0.08 <= h <= height * 0.75
            and _solid_ink(path, FPDFPageObj_GetFillColor, light=True)
        ):
            panels.append(box)
        if stroked.value and _solid_ink(path, FPDFPageObj_GetStrokeColor, light=False):
            strokes.append(box)

    # A bounded white area and drawing strokes provide evidence of an exercise
    # region. Keep working space and small labels with the drawing.
    for panel in panels:
        inset = max(
            2, round(min(panel.right - panel.left, panel.bottom - panel.top) * 0.022)
        )
        for space in _spaces_between_text(panel, text, inset):
            if any(space.contains(stroke) for stroke in strokes):
                yield space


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
    for bounds in _drawing_regions(page, page_box, device_box, text_boxes):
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
