from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class SourceBox:
    """Bounds in pixels on the rendered source page, from its top left."""

    left: int
    top: int
    right: int
    bottom: int

    def contains(self, other: "SourceBox") -> bool:
        return (
            self.left <= other.left <= other.right <= self.right
            and self.top <= other.top <= other.bottom <= self.bottom
        )

    def overlaps(self, other: "SourceBox") -> bool:
        return (
            self.left < other.right
            and other.left < self.right
            and self.top < other.bottom
            and other.top < self.bottom
        )


@dataclass(frozen=True)
class OcrWord:
    text: str
    uncertain: bool
    box: SourceBox | None = None
    color: str | None = None


@dataclass(frozen=True)
class SourceFigure:
    box: SourceBox
    png: bytes
    width_points: float


@dataclass(frozen=True)
class OcrParagraph:
    words: tuple[OcrWord, ...]
    role: Literal["body", "title", "section"] = "body"


@dataclass(frozen=True)
class OcrTable:
    cells: tuple[tuple[tuple[OcrWord, ...], ...], ...]
    column_widths: tuple[int, ...]


@dataclass(frozen=True)
class OcrPage:
    number: int
    lines: tuple[tuple[OcrWord, ...], ...]
    figures: tuple[SourceFigure, ...] = ()
    paragraphs: tuple[OcrParagraph | OcrTable, ...] | None = None
    printed_number: str | None = None


type PageReview = Callable[[bytes, OcrPage], OcrPage]


class OcrError(ValueError):
    """Local recognition could not produce a usable result."""
