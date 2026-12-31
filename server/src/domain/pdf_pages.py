import re

_PAGE_RANGE = re.compile(r"([0-9]{1,5})(?:\s*-\s*([0-9]{1,5}))?")


def parse_page_selection(value: str) -> tuple[int, ...]:
    intervals: list[tuple[int, int]] = []
    for part in value.split(","):
        interval = _PAGE_RANGE.fullmatch(part.strip())
        if interval is None:
            raise ValueError("Indique des pages comme 2,5-7.")
        first = int(interval[1])
        last = int(interval[2]) if interval[2] else first
        if not 1 <= first <= last:
            raise ValueError("Les pages commencent à 1 et les plages sont croissantes.")
        intervals.append((first, last))
    selected: list[int] = []
    for first, last in sorted(intervals):
        first_unseen = max(first, selected[-1] + 1) if selected else first
        selected.extend(range(first_unseen, last + 1))
    return tuple(selected)
