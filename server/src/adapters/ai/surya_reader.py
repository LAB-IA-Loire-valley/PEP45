import json
import subprocess
from io import BytesIO
from math import isfinite
from pathlib import Path

from lxml import etree, html
from PIL import Image

from src.adapters.pdf.pdf_heading import printed_footer_label
from src.domain.ocr import (
    OcrError,
    OcrPage,
    OcrParagraph,
    OcrTable,
    OcrWord,
    SourceBox,
    SourceFigure,
)

MAX_TABLE_SIDE = 60
VISUAL_KINDS = {
    "Picture": "figure",
    "Figure": "figure",
    "Diagram": "figure",
    "Equation": "formula",
    "Form": "answer",
}


class SuryaPageReader:
    def __init__(self, executable: str):
        self.executable = executable

    def __call__(self, image: bytes, page_number: int, width_points: float) -> OcrPage:
        return self._read(image, page_number, width_points, standalone_figure=False)

    def read_figure(
        self, image: bytes, page_number: int, width_points: float
    ) -> OcrPage:
        return self._read(image, page_number, width_points, standalone_figure=True)

    def _read(
        self,
        image: bytes,
        page_number: int,
        width_points: float,
        *,
        standalone_figure: bool,
    ) -> OcrPage:
        runner = Path(__file__).with_name("surya_runner.py")
        try:
            result = subprocess.run(
                [self.executable, str(runner)],
                input=image,
                capture_output=True,
                timeout=60,
                check=True,
            )
            prediction = json.loads(result.stdout)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise OcrError("La reconnaissance Surya est indisponible.") from error
        return parse_surya_page(
            image,
            prediction,
            page_number=page_number,
            width_points=width_points,
            standalone_figure=standalone_figure,
        )


def _coordinates(value) -> tuple[float, float, float, float] | None:
    if not isinstance(value, (tuple, list)) or len(value) != 4:
        return None
    if any(
        type(number) not in (int, float) or not isfinite(number) for number in value
    ):
        return None
    return tuple(value)


def _box(value, viewport, raster_size) -> SourceBox | None:
    coordinates = _coordinates(value)
    if coordinates is None:
        return None
    left, top, right, bottom = viewport
    x, y, x2, y2 = coordinates
    width, height = raster_size
    box = SourceBox(
        max(0, round((x - left) * width / (right - left))),
        max(0, round((y - top) * height / (bottom - top))),
        min(width, round((x2 - left) * width / (right - left))),
        min(height, round((y2 - top) * height / (bottom - top))),
    )
    return box if box.left < box.right and box.top < box.bottom else None


def _figure(raster, bounds: SourceBox, width_points: float, kind: str) -> SourceFigure:
    png = BytesIO()
    with raster.crop((bounds.left, bounds.top, bounds.right, bounds.bottom)) as region:
        region.save(png, "PNG")
    return SourceFigure(
        bounds,
        png.getvalue(),
        width_points * (bounds.right - bounds.left) / raster.width,
        kind,
    )


def _read_html(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        node = html.fragment_fromstring(value, create_parent="div")
    except (etree.ParserError, ValueError):
        return None
    for element in node.xpath(".//script|.//style|.//*[@class='img-desc']"):
        element.drop_tree()
    for element in node.xpath(".//br|.//p|.//div|.//li"):
        element.tail = " " + (element.tail or "")
    return node


def _table(node, box: SourceBox) -> OcrTable | None:
    tables = node.xpath(".//table[not(ancestor::table)]")
    if len(tables) != 1 or tables[0].xpath(".//table"):
        return None
    rows = tables[0].xpath("./tr|./thead/tr|./tbody/tr|./tfoot/tr")
    if not 1 <= len(rows) <= MAX_TABLE_SIDE:
        return None
    values = {}
    occupied = set()
    merges = []
    for row_index, row in enumerate(rows):
        column = 0
        for cell in row.xpath("./td|./th"):
            while (row_index, column) in occupied:
                column += 1
            try:
                height, width = (
                    int(cell.get("rowspan", "1")),
                    int(cell.get("colspan", "1")),
                )
            except ValueError:
                return None
            end_row, end_column = row_index + height, column + width
            if not (
                1 <= height
                and end_row <= len(rows)
                and 1 <= width
                and end_column <= MAX_TABLE_SIDE
            ):
                return None
            footprint = {
                (r, c)
                for r in range(row_index, end_row)
                for c in range(column, end_column)
            }
            if occupied & footprint:
                return None
            occupied.update(footprint)
            text = " ".join(cell.text_content().split())
            values[row_index, column] = (OcrWord(text, False),) if text else ()
            if height > 1 or width > 1:
                merges.append((row_index, column, end_row - 1, end_column - 1))
            column = end_column
    if not occupied:
        return None
    columns = max(c for _, c in occupied) + 1
    cells = tuple(
        tuple(values.get((r, c), ()) for c in range(columns)) for r in range(len(rows))
    )
    header_rows = 0
    for row in rows:
        entries = row.xpath("./td|./th")
        if row.getparent().tag != "thead" and (
            not entries or any(cell.tag != "th" for cell in entries)
        ):
            break
        header_rows += 1
    return OcrTable(cells, (1,) * columns, box, tuple(merges), header_rows)


def parse_surya_page(
    image: bytes,
    prediction,
    *,
    page_number: int,
    width_points: float,
    standalone_figure: bool = False,
) -> OcrPage:
    if not isinstance(prediction, dict) or not isinstance(
        prediction.get("blocks"), list
    ):
        raise OcrError("La page reconnue par Surya est invalide.")
    viewport = _coordinates(prediction.get("image_bbox"))
    if viewport is None or viewport[0] >= viewport[2] or viewport[1] >= viewport[3]:
        raise OcrError("Les coordonnées de Surya sont invalides.")

    blocks, lines, figures = [], [], []
    alerts = []
    review = False
    has_title = False
    number = None
    footers = set()
    with Image.open(BytesIO(image)) as raster:
        for entry in prediction["blocks"]:
            if not isinstance(entry, dict) or entry.get("error"):
                review = True
                continue
            box = _box(entry.get("bbox"), viewport, raster.size)
            label = entry.get("label")
            if box is None or not isinstance(label, str):
                review = True
                continue
            kind = VISUAL_KINDS.get(label)
            if kind:
                area = (box.right - box.left) * (box.bottom - box.top)
                if not standalone_figure and area >= raster.width * raster.height * 0.9:
                    review = True
                    continue
                figure = _figure(raster, box, width_points, kind)
                figures.append(figure)
                blocks.append(figure)
                if standalone_figure:
                    node = _read_html(entry.get("html"))
                    if node is not None:
                        for description in node.xpath(
                            './/*[contains(concat(" ",normalize-space(@class)," "), " img-desc ")]'
                        ):
                            description.drop_tree()
                        text = " ".join(node.text_content().split())
                        if text:
                            lines.append((OcrWord(text, False, box),))
                continue
            node = _read_html(entry.get("html"))
            if label == "Table":
                # When the cells contain several images, preserve the original
                # arrangement of the illustrations, labels and answer choices.
                illustrated = (
                    node is not None
                    and len(node.xpath(".//table//td[.//img] | .//table//th[.//img]"))
                    >= 2
                )
                table = (
                    _table(node, box) if node is not None and not illustrated else None
                )
                if table is None:
                    review = True
                    figure = _figure(
                        raster, box, width_points, "figure" if illustrated else "table"
                    )
                    figures.append(figure)
                    blocks.append(figure)
                    if illustrated:
                        alerts.append(
                            "Grille illustrée conservée en image. Vérifier la lisibilité."
                        )
                else:
                    blocks.append(table)
                continue
            if node is None:
                continue
            choices = node.xpath(".//li[.//input[@type='checkbox']]")
            if choices and len(choices) == len(node.xpath(".//li")):
                for index, choice in enumerate(choices):
                    top = box.top + (box.bottom - box.top) * index // len(choices)
                    bottom = box.top + (box.bottom - box.top) * (index + 1) // len(
                        choices
                    )
                    mark = "☒" if choice.xpath(".//input[@checked]") else "☐"
                    caption = " ".join(choice.text_content().split())
                    words = (
                        OcrWord(
                            f"{mark} {caption}",
                            False,
                            SourceBox(box.left, top, box.right, bottom),
                        ),
                    )
                    blocks.append(OcrParagraph(words, "answer", "Checkbox"))
                    lines.append(words)
                continue
            text = " ".join(node.text_content().split())
            if not text:
                continue
            if label == "PageFooter" and (footer := printed_footer_label(text)):
                footers.add(footer)
            if (
                label == "PageHeader"
                and box.top < raster.height * 0.16
                and text.isascii()
                and text.isdigit()
                and len(text) <= 4
            ):
                number = text
                continue
            role = "body"
            if label == "SectionHeader":
                title = not has_title and box.top < raster.height * 0.19
                role = "title" if title else "section"
                has_title |= title
            elif label == "Caption":
                role = "caption"
            words = (OcrWord(text, False, box),)
            blocks.append(OcrParagraph(words, role, label))
            lines.append(words)
        if not blocks and raster.convert("L").getextrema()[0] < 245:
            raise OcrError("Surya n’a retrouvé aucun bloc sur la page.")
    return OcrPage(
        page_number,
        tuple(lines),
        tuple(figures),
        tuple(blocks),
        number if has_title else None,
        review,
        alerts=tuple(dict.fromkeys(alerts)),
        source_label=next(iter(footers)) if len(footers) == 1 else None,
    )
