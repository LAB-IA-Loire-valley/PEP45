from bisect import bisect_right
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import combinations
from statistics import median, median_low

from pypdfium2 import PdfBitmap, PdfPage
from pypdfium2.raw import FPDF_PAGEOBJ_PATH

from src.domain.ocr import OcrParagraph, OcrTable, OcrWord, SourceBox


@dataclass(frozen=True)
class TableGrid:
    columns: tuple[int, ...]
    rows: tuple[int, ...]
    inferred_divider: bool = False

    @property
    def box(self) -> SourceBox:
        return SourceBox(self.columns[0], self.rows[0], self.columns[-1], self.rows[-1])


def _merge_rules(
    rules: Iterable[tuple[int, int, int]], tolerance: int
) -> list[tuple[int, int, int]]:
    axes: dict[int, list[tuple[int, int]]] = {}
    for axis, start, end in sorted(rules):
        key = next((known for known in axes if abs(known - axis) <= tolerance), axis)
        axes.setdefault(key, []).append((start, end))
    result = []
    for axis, intervals in axes.items():
        start, end = sorted(intervals)[0]
        for next_start, next_end in sorted(intervals)[1:]:
            if next_start > end + 2 * tolerance:
                result.append((axis, start, end))
                start = next_start
            end = max(end, next_end)
        result.append((axis, start, end))
    return result


def _column_divider_from_junctions(
    strokes: list[tuple[int, int, int]],
    rows: list[int],
    left: int,
    right: int,
    tolerance: int,
) -> int | None:
    if len(rows) < 5:
        return None
    junctions: list[int] = []
    for row in rows:
        left_ends = [
            end
            for y, start, end in strokes
            if abs(y - row) <= tolerance
            and abs(start - left) <= tolerance
            and left + (right - left) * 0.25 <= end <= right - (right - left) * 0.25
        ]
        right_starts = [
            start
            for y, start, end in strokes
            if abs(y - row) <= tolerance and abs(end - right) <= tolerance
        ]
        joins = {
            (end + start) // 2
            for end in left_ends
            for start in right_starts
            if abs(end - start) <= 2 * tolerance
        }
        if len(joins) == 1:
            junctions.append(joins.pop())
    if len(junctions) >= len(rows) - 1:
        divider = median_low(junctions)
        if max(abs(x - divider) for x in junctions) <= tolerance:
            return divider
    return None


def detect_grids(rules: Iterable[SourceBox], page_width: int) -> tuple[TableGrid, ...]:
    tolerance = max(3, round(page_width * 0.003))
    horizontal, vertical = [], []
    for box in rules:
        width, height = box.right - box.left, box.bottom - box.top
        if width >= page_width * 0.04 and height <= tolerance:
            horizontal.append(((box.top + box.bottom) // 2, box.left, box.right))
        if height >= page_width * 0.025 and width <= tolerance:
            vertical.append(((box.left + box.right) // 2, box.top, box.bottom))
    if len(horizontal) > 250 or len(vertical) > 180:
        return ()
    horizontal_strokes = horizontal
    horizontal = _merge_rules(horizontal_strokes, tolerance)
    vertical = _merge_rules(vertical, tolerance)
    candidates = []
    for (x1, top1, bottom1), (x2, top2, bottom2) in combinations(sorted(vertical), 2):
        if x2 - x1 < page_width * 0.19:
            continue
        top, bottom = max(top1, top2), min(bottom1, bottom2)
        ys = sorted(
            {
                y
                for y, start, end in horizontal
                if start <= x1 + tolerance <= x2 + tolerance <= end + 2 * tolerance
                and top - tolerance <= y <= bottom + tolerance
            }
        )
        if len(ys) < 3 or ys[-1] - ys[0] < page_width * 0.05:
            continue
        xs = sorted(
            {
                x
                for x, start, end in vertical
                if x1 <= x <= x2
                and start <= ys[0] + tolerance
                and end >= ys[-1] - tolerance
            }
        )
        divider = None
        if len(xs) == 2:
            divider = _column_divider_from_junctions(
                horizontal_strokes, ys, x1, x2, tolerance
            )
            if divider is not None:
                xs.insert(1, divider)
        if len(xs) >= 3 and min(b - a for a, b in zip(xs, xs[1:])) > tolerance * 3:
            candidates.append(TableGrid(tuple(xs), tuple(ys), divider is not None))

    def area(grid: TableGrid) -> int:
        return (grid.columns[-1] - grid.columns[0]) * (grid.rows[-1] - grid.rows[0])

    grids: list[TableGrid] = []
    for grid in sorted(candidates, key=area, reverse=True):
        if not any(grid.box.overlaps(other.box) for other in grids):
            grids.append(grid)
    return tuple(sorted(grids, key=lambda grid: grid.rows[0]))


def detect_pdf_grids(page: PdfPage, bitmap: PdfBitmap) -> tuple[TableGrid, ...]:
    positions = bitmap.get_posconv(page)

    def pixel_box(bounds) -> SourceBox:
        left, bottom, right, top = bounds
        x1, y1 = positions.to_bitmap(left, bottom)
        x2, y2 = positions.to_bitmap(right, top)
        return SourceBox(min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))

    return detect_grids(
        (
            pixel_box(path.get_bounds())
            for path in page.get_objects(filter=[FPDF_PAGEOBJ_PATH], max_depth=1)
        ),
        bitmap.width,
    )


def _has_column_gutter(cells: dict[tuple[int, int], list[OcrWord]], rows: int) -> bool:
    ratios = []
    for row in range(rows):
        left = [word.box for word in cells.get((row, 0), ()) if word.box is not None]
        right = [word.box for word in cells.get((row, 1), ()) if word.box is not None]
        if left and right:
            gap = min(box.left for box in right) - max(box.right for box in left)
            line_height = median(box.bottom - box.top for box in (*left, *right))
            if line_height > 0:
                ratios.append(gap / line_height)
    return len(ratios) >= 3 and median(ratios) >= 3


def reconstruct_tables(
    lines: tuple[tuple[OcrWord, ...], ...],
    grids: tuple[TableGrid, ...],
    page_width: int,
    read_cell: Callable[[SourceBox], tuple[OcrWord, ...]] | None = None,
) -> tuple[OcrParagraph | OcrTable, ...] | None:
    if not grids:
        return None
    blocks: list[tuple[int, OcrParagraph | OcrTable]] = []
    consumed: set[OcrWord] = set()
    for grid in grids:
        cells: dict[tuple[int, int], list[OcrWord]] = {}
        for line in lines:
            for word in line:
                if word.box is None:
                    continue
                x = (word.box.left + word.box.right) / 2
                y = (word.box.top + word.box.bottom) / 2
                row = bisect_right(grid.rows, y) - 1
                column = bisect_right(grid.columns, x) - 1
                if (
                    0 <= row < len(grid.rows) - 1
                    and 0 <= column < len(grid.columns) - 1
                ):
                    cells.setdefault((row, column), []).append(word)
        if len(cells) < 4 or len({column for _, column in cells}) < 2:
            continue
        if grid.inferred_divider and not _has_column_gutter(cells, len(grid.rows) - 1):
            continue
        consumed.update(word for cell in cells.values() for word in cell)
        if read_cell is not None:
            for (row, column), original in cells.items():
                box = SourceBox(
                    grid.columns[column] + 8,
                    grid.rows[row] + 8,
                    grid.columns[column + 1] - 8,
                    grid.rows[row + 1] - 8,
                )
                alternate = read_cell(box)
                before = "".join(
                    c for word in original for c in word.text.casefold() if c.isalnum()
                )
                after = "".join(
                    c for word in alternate for c in word.text.casefold() if c.isalnum()
                )
                digits = "".join(
                    c
                    for word in original
                    if not word.uncertain
                    for c in word.text
                    if c.isdigit()
                )
                if (
                    alternate
                    and digits == "".join(c for c in after if c.isdigit())
                    and SequenceMatcher(None, before, after).ratio() >= 0.7
                ):
                    cells[row, column] = list(alternate)
        table = OcrTable(
            tuple(
                tuple(
                    tuple(cells.get((row, column), ()))
                    for column in range(len(grid.columns) - 1)
                )
                for row in range(len(grid.rows) - 1)
            ),
            tuple(b - a for a, b in zip(grid.columns, grid.columns[1:])),
            grid.box,
        )
        blocks.append((grid.rows[0], table))
    if not blocks:
        return None
    is_first = True
    for line in lines:
        remaining = tuple(word for word in line if word not in consumed)
        boxes = [word.box for word in remaining if word.box is not None]
        if not boxes:
            continue
        x = (min(box.left for box in boxes) + max(box.right for box in boxes)) / 2
        role = (
            "title"
            if is_first and abs(x - page_width / 2) <= page_width * 0.12
            else "body"
        )
        blocks.append((min(box.top for box in boxes), OcrParagraph(remaining, role)))
        is_first = False
    return tuple(block for _, block in sorted(blocks, key=lambda entry: entry[0]))
