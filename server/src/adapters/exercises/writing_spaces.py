"""Keep handwriting areas at the original text or table position."""

from dataclasses import replace
from io import BytesIO

from src.adapters.ai.ollama_layout import _box
from src.adapters.exercises.visual_supports import _frame
from src.adapters.pdf.writing_grids import writing_grids
from src.domain.ocr import OcrParagraph, OcrTable, OcrWord, SourceFigure


def _grid_picture(raster, box, width_points):
    output = BytesIO()
    with raster.crop((box.left, box.top, box.right, box.bottom)) as crop:
        crop.save(output, "PNG")
    return SourceFigure(
        box,
        output.getvalue(),
        width_points * (box.right - box.left) / raster.width,
        "answer",
        (box,),
    )


def _inside(item, box):
    return (
        box.left * 2 <= item.left + item.right <= box.right * 2
        and box.top * 2 <= item.top + item.bottom <= box.bottom * 2
    )


def _already_visible(block, grid):
    if not isinstance(block, SourceFigure):
        return False
    overlap = max(
        0, min(block.box.right, grid.right) - max(block.box.left, grid.left)
    ) * max(0, min(block.box.bottom, grid.bottom) - max(block.box.top, grid.top))
    return overlap >= (grid.right - grid.left) * (grid.bottom - grid.top) * 0.85


def _area(box):
    return (box.right - box.left) * (box.bottom - box.top)


def _attach_prefix(blocks):
    """Keep a short answer starter on the same line as the adjacent grid."""
    for index in reversed(range(len(blocks))):
        grid = blocks[index]
        if not (
            isinstance(grid, SourceFigure)
            and grid.kind == "answer"
            and len(grid.writing_grids) == 1
        ):
            continue
        box = grid.writing_grids[0]
        for neighbour in (index - 1, index + 1):
            if not 0 <= neighbour < len(blocks):
                continue
            prefix = blocks[neighbour]
            if not (
                isinstance(prefix, OcrParagraph)
                and prefix.role in ("body", "answer")
                and len(" ".join(w.text for w in prefix.words)) <= 24
                and not prefix.writing_grids
            ):
                continue
            bounds = _box(prefix)
            if (
                bounds
                and box.top <= (bounds.top + bounds.bottom) / 2 <= box.bottom
                and 0 <= box.left - bounds.right <= 2 * (box.bottom - box.top)
            ):
                word = OcrWord("________", False, box, writing_grid=grid)
                blocks[neighbour] = replace(prefix, words=(*prefix.words, word))
                blocks.pop(index)
                break


def _inline(block, words, grids):
    """Use native positions to place each grid between the original text fragments."""
    bounds = _box(block)
    if not bounds or block.role in ("title", "section", "instruction"):
        return None
    native = [w for w in words if _inside(w.box, bounds)]
    if not native:
        return None
    actual = "".join(w.text for w in block.words)
    if "".join(actual.split()) != "".join("".join(w.text for w in native).split()):
        return None
    placed = []
    for grid in grids:
        box = grid.box
        if not _inside(box, bounds):
            continue
        row = [
            w for w in native if box.top <= (w.box.top + w.box.bottom) / 2 <= box.bottom
        ]
        if not row or not any(w.box.right <= box.left for w in row):
            continue
        # A glyph can touch the first or last pixel of a ruled region.
        tolerance = max(2, round((box.bottom - box.top) * 0.03))
        if any(
            w.box.left < box.right - tolerance and w.box.right > box.left + tolerance
            for w in row
        ):
            continue
        placed.append(grid)
    if not placed:
        return None
    # Keep the text of each visual row together, including short punctuation.
    rows = []
    for word in sorted(native, key=lambda w: w.box.top):
        if not rows or word.box.top >= rows[-1][0].box.bottom:
            rows.append([])
        rows[-1].append(word)
    result = []
    for row in rows:
        center = (row[0].box.top + row[0].box.bottom) / 2
        items = row + [
            OcrWord("________", False, g.box, writing_grid=g)
            for g in placed
            if g.box.top <= center <= g.box.bottom
        ]
        ordered = sorted(items, key=lambda w: w.box.left)
        if result and ordered[0].text == "•":
            result.append([])
        if not result:
            result.append([])
        result[-1].extend(ordered)
    if sum(w.writing_grid is not None for row in result for w in row) != len(placed):
        return None
    return [replace(block, words=tuple(row)) for row in result], placed


def _restore_frame(blocks, grid, raster, paths, width_points):
    """Reunite fragments only when the PDF encloses them in one shared frame."""
    frame = _frame(grid, paths, *raster.size)
    if not frame or not frame.contains(grid):
        return
    members = [
        i
        for i, block in enumerate(blocks)
        if (box := _box(block)) and _inside(box, frame)
    ]
    if len(members) < 2 or any(
        not isinstance(blocks[i], SourceFigure) for i in members
    ):
        return
    if any(
        _already_visible(blocks[i], grid) and blocks[i].kind == "figure"
        for i in members
    ):
        return
    if not any(blocks[i].kind == "figure" for i in members):
        return
    if any(
        (box := _box(block)) and box.overlaps(frame)
        for i, block in enumerate(blocks)
        if i not in members
    ):
        return
    picture = _grid_picture(raster, frame, width_points)
    blocks[members[0]] = replace(picture, kind="figure", writing_grids=(grid,))
    for i in reversed(members[1:]):
        blocks.pop(i)


def preserve_writing_grids(blocks, raster, native, width_points, alerts):
    words = [
        w for row in native.lines for w in row if w.box and w.box not in native.symbols
    ]
    if not words:
        for block in blocks:
            if isinstance(block, OcrParagraph):
                words.extend(w for w in block.words if w.box)
            elif isinstance(block, OcrTable):
                words.extend(
                    w for row in block.cells for cell in row for w in cell if w.box
                )
    regions = writing_grids(raster, [w.box for w in words])
    for box in regions:
        _restore_frame(blocks, box, raster, native.paths, width_points)
    remaining = []
    covered = {}
    redundant = set()
    for box in regions:
        candidates = [i for i, b in enumerate(blocks) if _already_visible(b, box)]
        if not candidates:
            remaining.append(_grid_picture(raster, box, width_points))
        else:
            owner = max(candidates, key=lambda i: _area(blocks[i].box))
            covered.setdefault(owner, []).append(box)
            # A visual model may identify the same grid again as a table.
            for i in candidates:
                if (
                    i != owner
                    and blocks[i].kind in ("table", "answer")
                    and blocks[owner].box.contains(blocks[i].box)
                    and _area(box) >= _area(blocks[i].box) * 0.6
                ):
                    redundant.add(i)
    for owner, grids in covered.items():
        figure = blocks[owner]
        box = grids[0]
        # A standalone answer can include a few stray pixels from the previous
        # line. Keep illustrated supports intact, including their captions.
        if (
            figure.kind == "answer"
            and len(grids) == 1
            and figure.box.contains(box)
            and _area(box) >= 0.75 * _area(figure.box)
            and not any(w.box.overlaps(box) for w in words)
        ):
            blocks[owner] = _grid_picture(raster, box, width_points)
        else:
            blocks[owner] = replace(figure, writing_grids=tuple(grids))
    if not regions:
        return False
    blocks[:] = [b for i, b in enumerate(blocks) if i not in redundant]
    result = []
    for block in blocks:
        if isinstance(block, OcrParagraph) and remaining:
            match = _inline(block, words, remaining)
            if match:
                paragraphs, placed = match
                for grid in placed:
                    remaining.remove(grid)
                result.extend(paragraphs)
                continue
        result.append(block)
        if isinstance(block, OcrTable) and block.box:
            for grid in list(remaining):
                if _inside(grid.box, block.box):
                    result.append(grid)
                    remaining.remove(grid)
    for grid in remaining:
        # A standalone grid belongs between the surrounding blocks. Do not
        # silently attach an ambiguous region across an exercise boundary.
        index = next(
            (
                i
                for i, block in enumerate(result)
                if (box := _box(block)) and box.top > grid.box.top
            ),
            len(result),
        )
        result.insert(index, grid)
        alerts.append(
            "Grille d’écriture conservée. Vérifier son association à la question."
        )
    _attach_prefix(result)
    blocks[:] = result
    return True
