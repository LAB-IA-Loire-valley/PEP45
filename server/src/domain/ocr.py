from dataclasses import dataclass


@dataclass(frozen=True)
class OcrWord:
    text: str
    uncertain: bool


@dataclass(frozen=True)
class OcrPage:
    number: int
    lines: tuple[tuple[OcrWord, ...], ...]


class OcrError(ValueError):
    """Local recognition could not produce a usable result."""
