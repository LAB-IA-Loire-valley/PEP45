from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import Base64Bytes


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
class SourceSpan:
    start: int
    end: int
    color: str | None = None
    family: str | None = None
    origin: Literal["native", "raster"] = "native"


@dataclass(frozen=True)
class OcrWord:
    text: str
    uncertain: bool
    box: SourceBox | None = None
    color: str | None = None
    source_bold: bool | None = None
    source_underline: bool | None = None
    source_spans: tuple[SourceSpan, ...] = ()
    writing_grid: "SourceFigure | None" = None


@dataclass(frozen=True)
class SourceFigure:
    box: SourceBox
    png: Base64Bytes
    width_points: float
    kind: Literal["figure", "formula", "answer", "table"] = "figure"
    writing_grids: tuple[SourceBox, ...] = ()


@dataclass(frozen=True)
class OcrParagraph:
    words: tuple[OcrWord, ...]
    role: Literal["body", "title", "section", "instruction", "caption", "answer"] = (
        "body"
    )
    label: str = ""
    spacing_hint: str | None = None

    @property
    def writing_grids(self) -> tuple[SourceBox, ...]:
        return tuple(w.writing_grid.box for w in self.words if w.writing_grid)


@dataclass(frozen=True)
class OcrTable:
    cells: tuple[tuple[tuple[OcrWord, ...], ...], ...]
    column_widths: tuple[int, ...]
    box: SourceBox | None = None
    merges: tuple[tuple[int, int, int, int], ...] = ()
    header_rows: int = 0


@dataclass(frozen=True)
class WorkHint:
    """The pupil's action and the target block in the original page."""

    kind: Literal["short", "trace", "support", "unknown"]
    block: int | None = None


@dataclass(frozen=True)
class Exercise:
    """Half-open range of blocks belonging to one task on the source page."""

    start: int
    end: int
    box: SourceBox
    number: int | None = None
    work: WorkHint | None = None


@dataclass(frozen=True)
class OcrPage:
    number: int
    lines: tuple[tuple[OcrWord, ...], ...]
    figures: tuple[SourceFigure, ...] = ()
    paragraphs: tuple[OcrParagraph | OcrTable | SourceFigure, ...] | None = None
    printed_number: str | None = None
    needs_layout_review: bool = False
    width_points: float | None = None
    exercises: tuple[Exercise, ...] = ()
    alerts: tuple[str, ...] = ()
    source_label: str | None = None
    raster_text: bool = False


type PageReview = Callable[[bytes, OcrPage], OcrPage]
type RasterReader = Callable[[bytes, int, float], OcrPage]


class OcrError(ValueError):
    """Local recognition could not produce a usable result."""
