"""Read the current Word revision in document order, including inline pictures."""

from dataclasses import dataclass
from io import BytesIO

from docx.oxml.ns import qn
from docx.text.run import Run
from PIL import Image, UnidentifiedImageError

from src.adapters.word.formatter import InvalidDocument


@dataclass(frozen=True)
class Picture:
    data: bytes
    alt: str
    width: int
    height: int
    extension: str


def paragraph_parts(paragraph):
    for element in paragraph._p.xpath("./w:r | ./w:hyperlink/w:r | ./w:fldSimple/w:r"):
        run = Run(element, paragraph)
        for child in element:
            if child.tag in (qn("w:t"), qn("w:tab"), qn("w:br"), qn("w:cr")):
                if child.text:
                    yield run, child.text
            elif child.tag == qn("w:drawing"):
                for drawing in child.xpath("./wp:inline | ./wp:anchor"):
                    blips = drawing.xpath(".//a:blip/@r:embed")
                    if not blips:
                        raise InvalidDocument(
                            "Un dessin Word ne peut pas être exporté comme image."
                        )
                    part = paragraph.part.related_parts.get(blips[0])
                    if part is None or not part.content_type.startswith("image/"):
                        raise InvalidDocument(
                            "Une image du document Word est indisponible."
                        )
                    extent = drawing.xpath("./wp:extent")[0]
                    description = drawing.xpath("./wp:docPr")[0]
                    data = part.blob
                    try:
                        with Image.open(BytesIO(data)) as image:
                            extension = {
                                "PNG": "png",
                                "JPEG": "jpg",
                                "GIF": "gif",
                                "BMP": "bmp",
                                "TIFF": "tif",
                            }.get(image.format)
                            if extension is None:
                                output = BytesIO()
                                image.save(output, "PNG")
                                data = output.getvalue()
                                extension = "png"
                    except (
                        UnidentifiedImageError,
                        OSError,
                        Image.DecompressionBombError,
                    ) as error:
                        raise InvalidDocument(
                            "Une image Word ne peut pas être convertie."
                        ) from error
                    yield (
                        run,
                        Picture(
                            data,
                            description.get("descr") or description.get("title") or "",
                            int(extent.get("cx")),
                            int(extent.get("cy")),
                            extension,
                        ),
                    )


def table_cells(table):
    """Yield each merged region once, with its zero-based position and spans."""
    positions = {}
    for y, row in enumerate(table.rows):
        for x, cell in enumerate(row.cells):
            if cell._tc not in positions:
                positions[cell._tc] = (y, x, cell)
            top, left, _ = positions[cell._tc][:3]
            positions[cell._tc] = (top, left, cell, y - top + 1, x - left + 1)
    return positions.values()
