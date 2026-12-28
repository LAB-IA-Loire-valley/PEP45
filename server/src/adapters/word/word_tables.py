"""Reflow editable tables while preserving the original row and column associations."""

import re
from copy import deepcopy
from functools import lru_cache
from itertools import groupby
from math import ceil

from docx.document import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.section import Section
from docx.shared import Twips
from docx.table import Table
from docx.text.hyperlink import Hyperlink
from docx.text.paragraph import Paragraph
from lxml.etree import _Element
from PIL import ImageFont

from src.adapters.reading.fonts import font_file
from src.adapters.word.word_layout import content_width, fit_table_width
from src.domain.profiles import ProfileSettings

REVIEW_TABLE = (
    "Tableau · vérifier les mots coupés et les en-têtes. "
    "Essayer un format plus large en gardant la taille du profil."
)
_NUMBER = re.compile(r"[+−-]?[0-9]+(?:[ ,.\u00a0\u202f][0-9]+)*(?:\s*%)?")
TABLE_WORD = re.compile(r"[^ \t\r\n]+")
_MEASURE_SPACE = re.compile(
    r"(?<=\d) +(?=(?:km|cm|mm|dm|m[²³]?|kg|mg|g|mL|cL|dL|L|h|min|s|€|%|°C)(?!\w))",
    re.IGNORECASE,
)


def adapt_native_tables(document: Document, settings: ProfileSettings) -> None:
    section = document.sections[-1]
    # The section properties at the end of each section describe its preceding content.
    for element in reversed(list(document.element.body)):
        if (properties := element.find(f"{qn('w:pPr')}/{qn('w:sectPr')}")) is not None:
            section = Section(properties, document.part)
        elif element.tag == qn("w:tbl"):
            table = Table(element, document)
            if adapt_table(table, section, settings, document):
                fit_table_width(table, content_width(section).twips)


def adapt_table(
    table: Table, section: Section, settings: ProfileSettings, document: Document
) -> bool:
    if settings.table_border_width is not None:
        for element in table._tbl.iter(qn("w:tbl")):
            _set_outline(element, round(settings.table_border_width * 8))
    if not settings.fit_tables:
        return False

    _prepare_table_text(table)
    original = tuple(
        column.width.twips if column.width else 0 for column in table.columns
    )
    if not original:
        return _flag(table, document)
    if not _reflowable_grid(table, len(original)):
        return _flag(table, document)

    rows = tuple(tuple(row.cells) for row in table.rows)
    if not rows:
        return False
    width = content_width(section).twips
    indent = table._tbl.tblPr.find(qn("w:tblInd"))
    if indent is not None and indent.get(qn("w:type")) == "dxa":
        width -= max(0, int(indent.get(qn("w:w"), "0")))
    minimums = _minimum_columns(table, rows, settings)
    header_count = _explicit_headers(table)
    labels = _numerical_rows(rows, header_count or 1)
    if not header_count and labels and _probable_header(rows[0]):
        header_count = 1

    if sum(minimums) <= width:
        _format_grid(table, _column_widths(original, minimums, width), header_count)
        return False
    if (
        not header_count
        or not labels
        or table._tbl.xpath(
            "./w:tr/w:tc/w:tcPr/w:gridSpan[not(@w:val='1')] | ./w:tr/w:tc/w:tcPr/w:vMerge"
        )
    ):
        return _flag(table, document)

    groups = _split_columns(minimums, width)
    if not groups or table._tbl.xpath(
        ".//w:bookmarkStart | .//w:bookmarkEnd | .//w:commentRangeStart | "
        ".//w:commentRangeEnd | .//w:commentReference | .//w:footnoteReference | "
        ".//w:endnoteReference | .//w:permStart | .//w:permEnd"
    ):
        return _flag(table, document)

    for index, columns in enumerate(groups):
        if index:
            spacer = OxmlElement("w:p")
            spacing = OxmlElement("w:spacing")
            spacing.set(qn("w:line"), "80")
            spacing.set(qn("w:lineRule"), "exact")
            spacing.set(qn("w:after"), "0")
            spacing.set(qn("w:before"), "0")
            spacer.get_or_add_pPr().append(spacing)
            table._tbl.addprevious(spacer)
        part = deepcopy(table._tbl)
        table._tbl.addprevious(part)
        for column_index, column in enumerate(list(part.tblGrid.gridCol_lst)):
            if column_index not in columns:
                part.tblGrid.remove(column)
        for row in part.tr_lst:
            for column_index, cell in enumerate(list(row.tc_lst)):
                if column_index not in columns:
                    row.remove(cell)
        part_table = Table(part, document)
        if settings.table_border_width is not None:
            _set_outline(part, round(settings.table_border_width * 8))
        widths = _column_widths(
            tuple(original[i] for i in columns),
            tuple(minimums[i] for i in columns),
            width,
        )
        _format_grid(part_table, widths, header_count)
    table._tbl.getparent().remove(table._tbl)
    return False


def _reflowable_grid(table: Table, columns: int) -> bool:
    return all(
        sum(cell.grid_span for cell in row.tc_lst) == columns
        and not row.xpath("./w:trPr/w:gridBefore | ./w:trPr/w:gridAfter")
        for row in table._tbl.tr_lst
    ) and not table._tbl.xpath(
        "./w:tblPr/w:tblpPr | ./w:tblPr/w:bidiVisual | "
        "./w:tblPr/w:tblCellSpacing | ./w:sdt | ./w:ins | ./w:del | "
        "./w:tr/w:sdt | ./w:tr/w:tc/w:tcPr/w:hMerge | "
        "./w:tr/w:trPr/w:tblCellSpacing | "
        ".//w:tbl | .//w:drawing | .//w:pict | .//w:object | .//w:sdt | "
        ".//w:ins | .//w:del | .//w:txbxContent | .//w:fldChar | .//w:fldSimple | "
        ".//w:tcPr/w:textDirection | .//w:tcPr/w:noWrap | .//w:tcPr/w:tcFitText | "
        ".//m:oMath | .//w:tab"
    )


@lru_cache(maxsize=64)
def _font(family: str, size: float, bold: bool, italic: bool):
    path = font_file(family, bold, italic)
    sample_size = round(4 * size)
    try:
        style = ("Bold" if bold else "") + ("Oblique" if italic else "")
        fallback = f"DejaVuSans-{style}.ttf" if style else "DejaVuSans.ttf"
        return ImageFont.truetype(path or fallback, sample_size)
    except OSError:
        return ImageFont.load_default(size=sample_size)


def _paragraph_runs(paragraph):
    for item in paragraph.iter_inner_content():
        yield from item.runs if isinstance(item, Hyperlink) else (item,)


def _prepare_table_text(table: Table) -> None:
    for row in table._tbl.tr_lst:
        height = row.xpath("./w:trPr/w:trHeight[@w:hRule='exact']")
        if height:
            height[0].set(qn("w:hRule"), "atLeast")
    for element in table._tbl.xpath("./w:tr/w:tc/w:p"):
        paragraph = Paragraph(element, table)
        nodes = [
            node
            for run in _paragraph_runs(paragraph)
            for node in run._r.findall(qn("w:t"))
        ]
        text = "".join(node.text or "" for node in nodes)
        if text != paragraph.text:
            continue
        replacement = _MEASURE_SPACE.sub(lambda match: "\u00a0" * len(match[0]), text)
        offset = 0
        if replacement != text:
            for node in nodes:
                end = offset + len(node.text or "")
                node.text = replacement[offset:end]
                offset = end


def _longest_word(paragraph, settings: ProfileSettings) -> int:
    text = ""
    metrics = []
    for run in _paragraph_runs(paragraph):
        font = run.font
        style = run.style.font
        family = font.name or style.name or paragraph.style.font.name or settings.font
        size = font.size.pt if font.size is not None else settings.font_size
        bold = (
            font.bold
            if font.bold is not None
            else bool(style.bold or paragraph.style.font.bold)
        )
        italic = (
            font.italic
            if font.italic is not None
            else bool(style.italic or paragraph.style.font.italic)
        )
        part = run.text.upper() if font.all_caps else run.text
        spacing = run._r.xpath("./w:rPr/w:spacing/@w:val")
        start = len(text)
        text += part
        metrics.append(
            (
                start,
                len(text),
                _font(family, size, bold, italic),
                int(spacing[0]) if spacing else 0,
            )
        )
    width = 0
    run_index = 0
    for word in TABLE_WORD.finditer(text):
        while metrics[run_index][1] <= word.start():
            run_index += 1
        span_index = run_index
        total = 0
        while span_index < len(metrics) and metrics[span_index][0] < word.end():
            start, end, font, spacing = metrics[span_index]
            part = text[max(start, word.start()) : min(end, word.end())]
            total += ceil(font.getlength(part) * 5) + spacing * len(part)
            span_index += 1
        width = max(width, total)
    return width


def _cell_width(cell, table: Table, settings: ProfileSettings) -> int:
    margin = 0
    for side, alias in (("left", "start"), ("right", "end")):
        direct = cell._tc.xpath(
            f"./w:tcPr/w:tcMar/w:{side} | ./w:tcPr/w:tcMar/w:{alias}"
        )
        default = table._tbl.xpath(
            f"./w:tblPr/w:tblCellMar/w:{side} | ./w:tblPr/w:tblCellMar/w:{alias}"
        )
        values = direct or default
        if not values:
            margin += 108
        elif values[0].get(qn("w:type")) == "dxa":
            margin += max(0, int(values[0].get(qn("w:w"), "0")))
    needed = 0
    for paragraph in cell.paragraphs:
        token_width = _longest_word(paragraph, settings)
        paragraph_indent = sum(
            max(0, indent.twips) if indent is not None else 0
            for indent in (
                paragraph.paragraph_format.left_indent,
                paragraph.paragraph_format.right_indent,
                paragraph.paragraph_format.first_line_indent,
            )
        )
        needed = max(needed, token_width + paragraph_indent)
    return needed + margin + 30


def _minimum_columns(table: Table, rows, settings: ProfileSettings) -> tuple[int, ...]:
    constraints = [[] for _ in range(len(table.columns) + 1)]
    for row in rows:
        column = 0
        for _, group in groupby(row, key=lambda cell: cell._tc):
            cell, *rest = group
            end = column + len(rest) + 1
            constraints[end].append((column, _cell_width(cell, table, settings)))
            column = end
    # Each cell constrains the sum of the columns it spans. Work left to
    # right so a merged cell can use the space in every column it covers.
    edges = [0]
    for intervals in constraints[1:]:
        required = max((edges[start] + width for start, width in intervals), default=0)
        edges.append(max(edges[-1] + 240, required))
    return tuple(
        right - left for left, right in zip(edges[:-1], edges[1:], strict=True)
    )


def _explicit_headers(table: Table) -> int:
    count = 0
    for row in table.rows:
        properties = row._tr.xpath("./w:trPr/w:tblHeader")
        if not properties or properties[0].get(qn("w:val")) in {"0", "false", "off"}:
            break
        count += 1
    return count if count < len(table.rows) else 0


def _probable_header(row) -> bool:
    values = tuple(cell.text.strip().casefold() for cell in row)
    return len(set(values)) == len(values) and all(
        any(c.isalpha() for c in value) for value in values
    )


def _numerical_rows(rows, header_count: int) -> bool:
    data = rows[header_count:]
    if len(data) < 2:
        return False
    labels = tuple(row[0].text.strip().casefold() for row in data)
    if len(set(labels)) != len(labels) or not all(
        any(c.isalpha() for c in label) for label in labels
    ):
        return False
    numbers = tuple(tuple(cell.text.strip() for cell in row[1:]) for row in data)
    return (
        all(any(row) for row in numbers)
        and all(any(column) for column in zip(*numbers, strict=True))
        and all(_NUMBER.fullmatch(value) for row in numbers for value in row if value)
    )


def _split_columns(minimums: tuple[int, ...], available: int) -> list[tuple[int, ...]]:
    label, *values = minimums
    if any(label + width > available for width in values):
        return []
    groups = []
    first = 1
    width = label
    for index, column in enumerate(values, 1):
        if width + column > available:
            groups.append((0, *range(first, index)))
            first = index
            width = label
        width += column
    groups.append((0, *range(first, len(minimums))))
    return groups


def _column_widths(
    original: tuple[int, ...], minimums: tuple[int, ...], available: int
) -> tuple[int, ...]:
    desired = tuple(
        max(old, minimum) for old, minimum in zip(original, minimums, strict=True)
    )
    if sum(desired) <= available:
        return desired
    remaining = available - sum(minimums)
    extras = tuple(
        value - minimum for value, minimum in zip(desired, minimums, strict=True)
    )
    return tuple(
        minimum + remaining * extra // sum(extras)
        for minimum, extra in zip(minimums, extras, strict=True)
    )


def _format_grid(table: Table, widths: tuple[int, ...], headers: int) -> None:
    table.autofit = False
    preferred = table._tbl.tblPr.find(qn("w:tblW"))
    if preferred is not None:
        preferred.set(qn("w:type"), "dxa")
        preferred.set(qn("w:w"), str(sum(widths)))
    for column, width in zip(table.columns, widths, strict=True):
        column.width = Twips(width)
    for index, row in enumerate(table.rows):
        column = 0
        for cell in row._tr.tc_lst:
            end = column + cell.grid_span
            cell.width = Twips(sum(widths[column:end]))
            column = end
        properties = row._tr.get_or_add_trPr()
        if properties.find(qn("w:cantSplit")) is None:
            properties.insert_element_before(
                OxmlElement("w:cantSplit"), "w:trHeight", "w:tblHeader"
            )
        if index < headers and properties.find(qn("w:tblHeader")) is None:
            properties.insert_element_before(
                OxmlElement("w:tblHeader"), "w:tblCellSpacing", "w:jc"
            )


def _set_outline(table: _Element, thickness: int) -> None:
    properties = table.tblPr
    borders = properties.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        properties.insert_element_before(
            borders,
            "w:shd",
            "w:tblLayout",
            "w:tblCellMar",
            "w:tblLook",
            "w:tblCaption",
            "w:tblDescription",
            "w:tblPrChange",
        )
    for edge, alias in (
        ("top", "top"),
        ("left", "start"),
        ("bottom", "bottom"),
        ("right", "end"),
    ):
        nodes = [
            node for node in borders if node.tag in {qn(f"w:{edge}"), qn(f"w:{alias}")}
        ]
        if not nodes:
            node = OxmlElement(f"w:{edge}")
            at = next(
                (
                    index
                    for index, edge_node in enumerate(borders)
                    if edge_node.tag in {qn("w:insideH"), qn("w:insideV")}
                ),
                len(borders),
            )
            borders.insert(at, node)
            nodes = [node]
        for node in nodes:
            _set_border(node, thickness)
    rows = [row.tc_lst for row in table.tr_lst if row.tc_lst]
    if not rows:
        return
    for cells, edges in (
        (rows[0], ("top",)),
        (rows[-1], ("bottom",)),
        ([row[0] for row in rows], ("left", "start")),
        ([row[-1] for row in rows], ("right", "end")),
    ):
        for cell in cells:
            for edge in edges:
                for node in cell.xpath(f"./w:tcPr/w:tcBorders/w:{edge}"):
                    _set_border(node, thickness)


def _set_border(node: _Element, thickness: int) -> None:
    if node.get(qn("w:val")) in {None, "nil", "none"}:
        node.set(qn("w:val"), "single")
    node.set(qn("w:sz"), str(thickness))


def _flag(table: Table, document: Document) -> bool:
    for row in table.rows:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                runs = [run for run in paragraph.runs if run.text.strip()]
                if runs:
                    document.add_comment(runs, text=REVIEW_TABLE, author="PEP45")
                    return True
    return True
