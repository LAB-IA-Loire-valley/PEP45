"""Preserve exercise boundaries and export editable PowerPoint shapes."""

from io import BytesIO

from docx.shared import Emu
from docx.table import Table
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Pt

from src.adapters.reading.fonts import measurement_font
from src.adapters.word.formatter import EXERCISE_STYLE, SECTION_STYLE, TITLE_STYLE
from src.adapters.word.word_content import Picture, paragraph_parts, table_cells
from src.adapters.word.word_exercises import read_marks
from src.adapters.word.word_layout import exercise_starts
from src.adapters.word.word_pagination import SOURCE_MARK

PPTX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.presentationml.presentation"
)
WIDTH = 960
HEIGHT = 540
MARGIN = 32
AVAILABLE = WIDTH - 2 * MARGIN


def _groups(document):
    blocks = list(document.iter_inner_content())
    marks = {exercise.beginning for exercise in read_marks(document)}
    starts = set()
    pages = set()
    for i, block in enumerate(blocks):
        names = block._element.xpath(".//w:bookmarkStart/@w:name")
        if marks.intersection(names) or (
            not isinstance(block, Table) and block.style.name == EXERCISE_STYLE
        ):
            starts.add(i)
        if any(
            (match := SOURCE_MARK.fullmatch(name)) and match[2] == "B" for name in names
        ):
            pages.add(i)
        if not isinstance(block, Table) and block.paragraph_format.page_break_before:
            pages.add(i)
    if not starts:
        starts.update(
            exercise_starts(
                "" if isinstance(block, Table) else block.text for block in blocks
            )
        )
        for index in sorted(starts):
            if (
                index
                and not isinstance(blocks[index - 1], Table)
                and blocks[index - 1].style.name.startswith("Heading")
            ):
                starts.remove(index)
                starts.add(index - 1)
    if not starts:
        starts = pages
    boundaries = [0, *sorted(starts - {0}), len(blocks)]
    for first, last in zip(boundaries, boundaries[1:]):
        yield blocks[first:last]


def _size(run):
    return min(36, max(14, run.font.size.pt if run.font.size else 21))


def _height(parts, width):
    """Estimate wrapping with the same font lookup as the Word table layout."""
    line_width = line_height = height = 0
    for run, text in parts:
        size = _size(run)
        font = measurement_font(
            run.font.name or "Arial", size, bool(run.bold), bool(run.italic)
        )
        for index, line in enumerate(text.split("\n")):
            if index:
                height += line_height or size * 1.25
                line_width = line_height = 0
            for word in line.split(" "):
                length = font.getlength(word + " ") / 4
                if line_width and line_width + length > width:
                    height += line_height
                    line_width = line_height = 0
                line_width += length
                line_height = max(line_height, size * 1.25)
    return height + line_height + 6


def _write_text(frame, parts, *, heading=False):
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.margin_left = frame.margin_right = Pt(0)
    frame.margin_top = frame.margin_bottom = Pt(0)
    paragraph = frame.paragraphs[0]
    for run, text in parts:
        for index, line in enumerate(text.split("\n")):
            if index:
                paragraph.add_line_break()
            item = paragraph.add_run()
            item.text = line
            item.font.name = run.font.name or "Arial"
            item.font.size = Pt(_size(run))
            item.font.bold = heading or bool(run.bold)
            item.font.italic = bool(run.italic)
            item.font.underline = bool(run.underline)
            item.font.color.rgb = RGBColor.from_string(
                "074C80" if heading else "132B42"
            )


def _add_table(slide, table, top, left, available):
    rows, cols = len(table.rows), len(table.columns)
    if not rows or not cols:
        return 0
    grid = slide.shapes.add_table(
        rows, cols, Pt(left), Pt(top), Pt(available), Pt(rows * 35)
    ).table
    heights = [35] * rows
    pictures = []
    for y, x, source, height, width in table_cells(table):
        cell = grid.cell(y, x)
        if height > 1 or width > 1:
            cell.merge(grid.cell(y + height - 1, x + width - 1))
        parts = []
        for paragraph in source.paragraphs:
            if parts:
                parts.append((parts[-1][0], "\n"))
            for run, part in paragraph_parts(paragraph):
                if isinstance(part, Picture):
                    pictures.append((y, x, width, part))
                else:
                    parts.append((run, part))
        _write_text(cell.text_frame, parts, heading=y == 0)
        cell.fill.solid()
        cell.fill.fore_color.rgb = RGBColor.from_string("E3F1FB" if not y else "F3F7FA")
        needed = _height(parts, available * width / cols - 16) + 10
        heights[y] = max(heights[y], needed / height)
    offsets = heights.copy()
    for y, x, width, picture in pictures:
        max_width = max(1, available * width / cols - 14)
        size = min(max_width / picture.width, 120 / picture.height, 1 / 12700)
        image_width, image_height = picture.width * size, picture.height * size
        center = left + available * (x + width / 2) / cols
        _picture(
            slide,
            picture,
            center,
            top + sum(heights[:y]) + offsets[y],
            image_width,
            image_height,
        )
        offsets[y] += image_height + 6
        heights[y] = offsets[y]
    for row, height in zip(grid.rows, heights, strict=True):
        row.height = Pt(height)
    return sum(heights)


def _picture(slide, part, center, top, width, height):
    picture = slide.shapes.add_picture(
        BytesIO(part.data), Pt(center - width / 2), Pt(top), Pt(width), Pt(height)
    )
    picture._element.nvPicPr.cNvPr.set("descr", part.alt)


def _add_paragraph(slide, paragraph, top, left, available):
    heading = paragraph.style.name.startswith(
        ("Heading", "Title", TITLE_STYLE, SECTION_STYLE, EXERCISE_STYLE)
    )
    parts = []
    for run, part in paragraph_parts(paragraph):
        if isinstance(part, Picture):
            if parts:
                top = _add_text(slide, parts, top, heading, left, available)
                parts.clear()
            width, height = Emu(part.width).pt, Emu(part.height).pt
            if width <= 0 or height <= 0:
                continue
            scale = min(
                available / width, 220 / height, 1.5 if available == AVAILABLE else 1
            )
            _picture(
                slide, part, left + available / 2, top, width * scale, height * scale
            )
            top += height * scale + 8
        else:
            parts.append((run, part))
    return _add_text(slide, parts, top, heading, left, available) if parts else top


def _add_text(slide, parts, top, heading, left, available):
    height = _height(parts, available)
    text = slide.shapes.add_textbox(Pt(left), Pt(top), Pt(available), Pt(height))
    _write_text(text.text_frame, parts, heading=heading)
    return top + height + 6


def _column(slide, blocks, left, width):
    top = MARGIN
    for block in blocks:
        if isinstance(block, Table):
            top += _add_table(slide, block, top, left, width) + 12
        else:
            top = _add_paragraph(slide, block, top, left, width)
        yield top


def _layout(slide, blocks):
    positions = list(_column(slide, blocks, MARGIN, AVAILABLE))
    if not positions or positions[-1] <= HEIGHT - MARGIN:
        return True
    # Keep captions beside their support and move only whole blocks.
    candidates = [
        i
        for i in range(1, len(blocks))
        if (isinstance(blocks[i], Table) or blocks[i].style.name != "Caption")
        and (
            isinstance(blocks[i - 1], Table)
            or not blocks[i - 1].paragraph_format.keep_with_next
        )
    ]
    if not candidates:
        return False
    center = (positions[-1] + MARGIN) / 2
    split = min(candidates, key=lambda i: abs(positions[i - 1] - center))
    for shape in list(slide.shapes):
        slide.shapes._spTree.remove(shape._element)
    width = (AVAILABLE - MARGIN) / 2
    first = list(_column(slide, blocks[:split], MARGIN, width))
    second = list(_column(slide, blocks[split:], WIDTH / 2 + MARGIN / 2, width))
    return max(first[-1], second[-1]) <= HEIGHT - MARGIN


def export_powerpoint(document) -> tuple[bytes, tuple[int, ...]]:
    presentation = Presentation()
    presentation.slide_width = Pt(WIDTH)
    presentation.slide_height = Pt(HEIGHT)
    overflow = []
    for index, blocks in enumerate(_groups(document), 1):
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        if not _layout(slide, blocks):
            overflow.append(index)
            warning = "Débordement : vérifiez la mise en page de cette diapositive."
            slide.notes_slide.notes_text_frame.text = warning
            alert = slide.shapes.add_textbox(Pt(MARGIN), Pt(4), Pt(AVAILABLE), Pt(24))
            alert.text_frame.text = warning
            alert.text_frame.paragraphs[0].font.size = Pt(13)
            alert.text_frame.paragraphs[0].font.color.rgb = RGBColor.from_string(
                "A33D10"
            )
    output = BytesIO()
    presentation.save(output)
    return output.getvalue(), tuple(overflow)
