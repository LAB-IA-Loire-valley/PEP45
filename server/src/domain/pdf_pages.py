import re

MAX_SELECTED_PAGES = 30
_PAGE_RANGE = re.compile(r"([0-9]{1,5})(?:\s*-\s*([0-9]{1,5}))?")


def parse_page_selection(value: str) -> tuple[int, ...]:
    selected: set[int] = set()
    for part in value.split(","):
        interval = _PAGE_RANGE.fullmatch(part.strip())
        if interval is None:
            raise ValueError("Indique des pages comme 2,5-7.")
        first = int(interval[1])
        last = int(interval[2]) if interval[2] else first
        if not 1 <= first <= last:
            raise ValueError("Les pages commencent à 1 et les plages sont croissantes.")
        if last - first >= MAX_SELECTED_PAGES:
            raise ValueError(f"Sélectionne au maximum {MAX_SELECTED_PAGES} pages.")
        selected.update(range(first, last + 1))
        if len(selected) > MAX_SELECTED_PAGES:
            raise ValueError(f"Sélectionne au maximum {MAX_SELECTED_PAGES} pages.")
    return tuple(sorted(selected))
