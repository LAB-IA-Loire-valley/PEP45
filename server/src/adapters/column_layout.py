from collections.abc import Callable
from dataclasses import dataclass
from statistics import median

from src.domain.ocr import OcrParagraph, OcrWord, SourceBox


@dataclass(frozen=True)
class _Row:
    words: tuple[OcrWord, ...]
    box: SourceBox

    @property
    def x(self) -> float:
        return (self.box.left + self.box.right) / 2

    @property
    def y(self) -> float:
        return (self.box.top + self.box.bottom) / 2


def _row(words: tuple[OcrWord, ...]) -> _Row:
    boxes = tuple(word.box for word in words if word.box is not None)
    return _Row(
        tuple(sorted(words, key=lambda word: word.box.left)),
        SourceBox(
            min(box.left for box in boxes),
            min(box.top for box in boxes),
            max(box.right for box in boxes),
            max(box.bottom for box in boxes),
        ),
    )


def _physical_rows(
    lines: tuple[tuple[OcrWord, ...], ...], line_height: float
) -> list[_Row]:
    grouped: list[_Row] = []
    for row in sorted((_row(line) for line in lines if line), key=lambda row: row.y):
        if grouped and row.y - grouped[-1].y <= line_height * 0.6:
            row = _row((*grouped.pop().words, *row.words))
        grouped.append(row)
    return grouped


def _split(
    row: _Row, middle: int, gutter: float
) -> tuple[tuple[OcrWord, ...], tuple[OcrWord, ...]] | None:
    left = tuple(word for word in row.words if word.box.right <= middle)
    right = tuple(word for word in row.words if word.box.left >= middle)
    if len(left) + len(right) != len(row.words):
        return None
    if left and right and right[0].box.left - left[-1].box.right < gutter:
        return None
    return left, right


def _recover_titles(
    row: _Row,
    width: int,
    height: int,
    line_height: float,
    recover: Callable[[SourceBox], tuple[OcrWord, ...]],
) -> tuple[tuple[OcrWord, ...], tuple[OcrWord, ...]] | None:
    side = int(row.x > width / 2)
    center = width * (0.25 if side == 0 else 0.75)
    if len(row.words) > 5 or abs(row.x - center) > width * 0.12:
        return None
    pad = round(line_height * 2)
    mirrored = SourceBox(
        max(0 if side else width // 2, width - row.box.right - pad),
        max(0, row.box.top - round(line_height / 2)),
        min(width // 2 if side else width, width - row.box.left + pad),
        min(height, row.box.bottom + round(line_height / 2)),
    )
    found = recover(mirrored)
    if not found:
        return None
    return (found, row.words) if side else (row.words, found)


def reconstruct_numbered_heading(
    lines: tuple[tuple[OcrWord, ...], ...], width: int, height: int
) -> tuple[OcrParagraph, ...] | None:
    """Find a centered heading below a separately recognized page badge."""
    candidates = []
    for index, words in enumerate(lines):
        if not words or any(word.box is None for word in words):
            continue
        row = _row(words)
        if (
            height * 0.057 <= row.box.top <= height * 0.135
            and abs(row.x - width / 2) <= width * 0.12
            and len("".join(word.text for word in words)) >= 6
        ):
            candidates.append((index, row))
    if not candidates:
        return None
    candidates.sort(key=lambda candidate: candidate[1].y)
    index, first = candidates[0]
    included = {index}
    title = first.words
    if len(candidates) > 1:
        index, second = candidates[1]
        line_height = max(
            first.box.bottom - first.box.top, second.box.bottom - second.box.top
        )
        if second.y - first.y <= line_height * 1.8:
            title += second.words
            included.add(index)
    return (
        OcrParagraph(title, "title"),
        *(
            OcrParagraph(words)
            for index, words in enumerate(lines)
            if index not in included
        ),
    )


def reconstruct_columns(
    lines: tuple[tuple[OcrWord, ...], ...],
    width: int,
    height: int,
    recover_heading: Callable[[SourceBox], tuple[OcrWord, ...]],
) -> tuple[OcrParagraph, ...] | None:
    words = [word for line in lines for word in line]
    if not words or any(word.box is None for word in words):
        return None
    line_height = median(word.box.bottom - word.box.top for word in words)
    if line_height <= 0:
        return None
    rows = _physical_rows(lines, line_height)
    middle = width // 2
    gutter = max(width * 0.035, line_height * 1.4)
    halves = [_split(row, middle, gutter) for row in rows]
    paired = [i for i, pair in enumerate(halves) if pair and min(map(len, pair)) >= 2]
    if len(paired) < 3:
        return None
    first, last = paired[0], paired[-1]
    if any(pair is None for pair in halves[first : last + 1]):
        return None
    while (
        last + 1 < len(rows)
        and halves[last + 1] is not None
        and rows[last + 1].y - rows[last].y <= line_height * 3
    ):
        last += 1
    body = [pair for pair in halves[first : last + 1] if pair is not None]
    titles: tuple[tuple[OcrWord, ...], tuple[OcrWord, ...]] = ((), ())
    if first and rows[first].y - rows[first - 1].y <= line_height * 10:
        previous = halves[first - 1]
        if previous and bool(previous[0]) != bool(previous[1]):
            recovered = _recover_titles(
                rows[first - 1], width, height, line_height, recover_heading
            )
            if recovered is not None:
                first -= 1
                titles = recovered

    if not any(titles):
        baseline = [
            median(pair[side][0].box.left for pair in body if pair[side])
            for side in (0, 1)
        ]
        left_title, right_title = (), ()
        consumed = 0
        # Centered captions sit farther from each column's aligned body edge.
        for left, right in body[:2]:
            if not all(
                1 <= len(half) <= 6
                and half[0].box.left >= baseline[side] + width * 0.04
                for side, half in enumerate((left, right))
            ):
                break
            left_title += left
            right_title += right
            consumed += 1
        if left_title:
            titles = (left_title, right_title)
            body = body[consumed:]
    if not any(titles):
        return None

    prefix = rows[:first]
    result: list[OcrParagraph] = []
    if prefix and abs(prefix[0].x - middle) <= width * 0.12:
        title = prefix.pop(0)
        words = title.words
        if (
            prefix
            and abs(prefix[0].x - middle) <= width * 0.12
            and prefix[0].y - title.y <= line_height * 3.5
        ):
            words += prefix.pop(0).words
        result.append(OcrParagraph(words, "title"))
    result.extend(OcrParagraph(row.words) for row in prefix)
    for side, title in enumerate(titles):
        if title:
            result.append(OcrParagraph(title, "section"))
        result.extend(OcrParagraph(pair[side]) for pair in body if pair[side])
    result.extend(OcrParagraph(row.words) for row in rows[last + 1 :])
    return tuple(result)
