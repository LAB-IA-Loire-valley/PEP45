"""Apply line markings to the final, paginated PDF."""

import re
from contextlib import closing
from ctypes import byref, c_uint
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject
from pypdfium2 import PdfDocument, raw

from src.domain.reading import LineMarking

_PAGINATION = re.compile(r"^(?:Manuel|SourcePDF).+?[•·]Adaptation\d+$", re.I)


def _bounds(row):
    return (
        min(fragment[1] for fragment in row),
        min(fragment[2] for fragment in row),
        max(fragment[3] for fragment in row),
        max(fragment[4] for fragment in row),
    )


def _same_line_with_script(first, second):
    x0, y0, x1, y1 = _bounds(first)
    x2, y2, x3, y3 = _bounds(second)
    short, tall = sorted((y1 - y0, y3 - y2))
    overlap = min(y1, y3) - max(y0, y2)
    gap = max(x0, x2) - min(x1, x3)
    return short < tall * 0.8 and overlap >= short * 0.45 and gap < 4


def _lines(page, textpage, double_a5):
    columns = ([], []) if double_a5 else ([],)
    center = page.get_width() / 2
    for item in page.get_objects(
        filter=(raw.FPDF_PAGEOBJ_TEXT,), max_depth=1, textpage=textpage
    ):
        matrix = item.get_matrix()
        left, bottom, right, top = item.get_bounds()
        # The matrix supplies the baseline even when diacritics and descenders differ.
        if abs(matrix.b) > 0.1 or abs(matrix.c) > 0.1 or right <= left or top <= bottom:
            continue
        if double_a5 and left < center < right:
            continue
        columns[int(double_a5 and left >= center)].append(
            (matrix.f, left, bottom, right, top, item)
        )
    for column in columns:
        column.sort(key=lambda t: -t[0])
        rows = []
        for entry in column:
            if rows and abs(rows[-1][0][0] - entry[0]) <= 0.9:
                rows[-1].append(entry)
            else:
                rows.append([entry])
        joined = []
        for row in rows:
            if joined and _same_line_with_script(joined[-1], row):
                joined[-1].extend(row)
            else:
                joined.append(row)
        eligible = []
        for row in joined:
            row.sort(key=lambda t: t[1])
            text = "".join("".join(t[-1].extract().split()) for t in row)
            if (
                text
                and not _PAGINATION.match(text)
                and any(min(_ink(fragment[-1])[:3]) < 245 for fragment in row)
            ):
                eligible.append(row)
        yield eligible


def _ink(item):
    red, green, blue, alpha = (c_uint() for _ in range(4))
    if not raw.FPDFPageObj_GetFillColor(
        item.raw, byref(red), byref(green), byref(blue), byref(alpha)
    ):
        return 0, 0, 0, 0
    return red.value, green.value, blue.value, alpha.value


def _plain_ink(item):
    red, green, blue, alpha = _ink(item)
    return alpha == 255 and max(red, green, blue) <= 40


def _color(color, grayscale):
    red, green, blue = bytes.fromhex(color)
    if grayscale:
        gray = round(0.2126 * red + 0.7152 * green + 0.0722 * blue)
        return gray, gray, gray
    return red, green, blue


def _background(row, rgb):
    left, bottom, right, top = _bounds(row)
    red, green, blue = (channel / 255 for channel in rgb)
    return (
        f"{red:.4f} {green:.4f} {blue:.4f} rg "
        f"{left - 0.75:.3f} {bottom - 1:.3f} "
        f"{right - left + 1.5:.3f} {top - bottom + 2:.3f} re f\n"
    )


def _ink_ranges(source):
    with PdfReader(source) as reader:
        marks = {}
        for key, entry in reader.named_destinations.items():
            name = key.lstrip("/")
            if (
                name.startswith("PepLineInk")
                and entry.left is not None
                and entry.top is not None
            ):
                marks[name] = (
                    reader.get_destination_page_number(entry),
                    float(entry.left),
                    float(entry.top),
                )
    return [
        (start, marks[name[:-1] + "E"])
        for name, start in marks.items()
        if name.endswith("B") and name[:-1] + "E" in marks
    ]


def _protected(item, page_number, center, ranges):
    left, bottom, right, top = item.get_bounds()
    height = top - bottom
    column = left >= center
    order = page_number, column
    for (first, x1, y1), (last, x2, y2) in ranges:
        start, end = (first, x1 >= center), (last, x2 >= center)
        if not start <= order <= end:
            continue
        if order == start and (
            bottom > y1 + 1
            or (top + height * 0.85 >= y1 >= bottom - 1 and right <= x1 + 0.4)
        ):
            continue
        if order == end and (
            top + height * 0.85 < y2
            or (top + height * 0.85 >= y2 >= bottom - 1 and left >= x2 - 0.4)
        ):
            continue
        return True
    return False


def mark_rendered_lines(
    source: Path,
    target: Path,
    settings: LineMarking,
    *,
    double_a5: bool,
    grayscale: bool = False,
):
    palette = [_color(color, grayscale) for color in settings.palette]
    ranges = _ink_ranges(source) if settings.mode == "color" else ()
    backgrounds = []
    with PdfDocument(source) as pdf:
        for page_number, page in enumerate(pdf):
            boxes = []
            changed = False
            center = page.get_width() / 2 if double_a5 else float("inf")
            protected = [
                pair for pair in ranges if pair[0][0] <= page_number <= pair[1][0]
            ]
            try:
                with closing(page.get_textpage()) as textpage:
                    for column in _lines(page, textpage, double_a5):
                        for index, row in enumerate(column[:: settings.cadence]):
                            rgb = palette[index % len(palette)]
                            if settings.mode == "highlight":
                                boxes.append(_background(row, rgb))
                                continue
                            for *_, item in row:
                                if _plain_ink(item) and not _protected(
                                    item, page_number, center, protected
                                ):
                                    changed |= bool(
                                        raw.FPDFPageObj_SetFillColor(
                                            item.raw, *rgb, 255
                                        )
                                    )
                if changed:
                    page.gen_content()
                backgrounds.append(boxes)
            finally:
                page.close()
        if settings.mode == "color":
            pdf.save(target)
            return

    writer = PdfWriter(clone_from=source)
    for page, rectangles in zip(writer.pages, backgrounds, strict=True):
        if not rectangles:
            continue
        contents = page.get_contents()
        stream = DecodedStreamObject()
        stream.set_data(
            ("q\n" + "".join(rectangles) + "Q\n").encode("ascii")
            + (contents.get_data() if contents is not None else b"")
        )
        page.replace_contents(stream.flate_encode())
    writer.write(target)
