from io import BytesIO

from PIL.Image import Image, Resampling
from pypdfium2 import PdfBitmap, PdfPage
from pypdfium2.raw import (
    FPDF_PAGEOBJ_IMAGE,
    FPDF_PAGEOBJ_TEXT,
    FPDF_TEXTRENDERMODE_CLIP,
    FPDF_TEXTRENDERMODE_INVISIBLE,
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


def extract_isolated_figures(
    page: PdfPage, bitmap: PdfBitmap, raster: Image
) -> tuple[SourceFigure, ...]:
    """Capture isolated images on a page with visible PDF text."""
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
    results: dict[SourceBox, SourceFigure] = {}
    for image in page.get_objects(filter=[FPDF_PAGEOBJ_IMAGE], max_depth=1):
        bounds = device_box(image.get_bounds())
        if (
            bounds in results
            or bounds.left >= bounds.right
            or bounds.top >= bounds.bottom
            or not page_box.contains(bounds)
            or any(bounds.overlaps(text_box) for text_box in text_boxes)
        ):
            continue
        with raster.crop(
            (bounds.left, bounds.top, bounds.right, bounds.bottom)
        ) as region:
            png = BytesIO()
            region.save(png, format="PNG")
        rendered_width = (bounds.right - bounds.left) / raster.width
        results[bounds] = SourceFigure(
            bounds, png.getvalue(), rendered_width * page.get_width()
        )
    return tuple(results.values())
